#include "ota.hpp"
#ifndef VEYRA_DEMO
#include "ota_protocol.hpp"
#include "veyra_ota_config.hpp"
#include <Arduino.h>
#include <Preferences.h>
#include <atomic>
#include <cJSON.h>
#include <esp_crt_bundle.h>
#include <esp_http_client.h>
#include <esp_ota_ops.h>
#include <esp_timer.h>
#include <nvs_flash.h>
#include <mbedtls/pk.h>
#include <mbedtls/sha256.h>
#if __has_include("veyra_local_ca.hpp")
#include "veyra_local_ca.hpp"
#endif

#ifndef CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
#error OTA requires a rollback-capable Arduino framework and bootloader
#endif
#define STR_INNER(x) #x
#define STR(x) STR_INNER(x)
// Kept in the image and checked by the offline packager and backend.
static const char buildIdentity[] = "VEYRA_OTA_ID:" VEYRA_OTA_HARDWARE ":" STR(VEYRA_FIRMWARE_VERSION) ":";

// Arduino otherwise accepts the new image before display/network initialization.
extern "C" bool verifyRollbackLater() {
    // Prevent Arduino's automatic erase-on-NVS-error path from destroying pairing.
    if (nvs_flash_init() != ESP_OK) {
        esp_ota_mark_app_invalid_rollback_and_reboot();
        esp_restart();
    }
    return true;
}
namespace veyra {
namespace {
std::atomic<uint32_t> networkHeartbeat{0};
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
OtaDisplay display{};
uint32_t displayUntil = 0;
void show(const char *text, unsigned progress = 101, bool transient = false) {
    OtaDisplay next{};
    if (progress <= 100) snprintf(next.text, sizeof(next.text), "%s · %u %%", text, progress);
    else snprintf(next.text, sizeof(next.text), "%s", text);
    portENTER_CRITICAL(&lock); display = next; displayUntil = transient ? millis() + 15000 : 0; portEXIT_CRITICAL(&lock);
}
std::atomic<bool> pendingBoot{false};
esp_timer_handle_t bootTimer = nullptr;
void bootTimeout(void *) { esp_ota_mark_app_invalid_rollback_and_reboot(); esp_restart(); }

struct Http {
    esp_http_client_handle_t client{};
    Http(const Settings &settings, const char *path, const char *body = nullptr) {
        String url(settings.server); if (url.endsWith("/")) url.remove(url.length()-1); url += path;
        esp_http_client_config_t config{};
        config.url = url.c_str(); config.timeout_ms = 10000; config.disable_auto_redirect = true;
        config.method = body ? HTTP_METHOD_POST : HTTP_METHOD_GET;
#ifdef VEYRA_LOCAL_ROOT_CA
        config.cert_pem = VEYRA_LOCAL_ROOT_CA;
#else
        config.crt_bundle_attach = esp_crt_bundle_attach;
#endif
        client = esp_http_client_init(&config);
        if (!client) return;
        String auth = String("Bearer ") + settings.key;
        esp_http_client_set_header(client, "Authorization", auth.c_str());
        esp_http_client_set_header(client, "Content-Type", "application/json");
        int length = body ? strlen(body) : 0;
        if (esp_http_client_open(client, length) != ESP_OK ||
            (length && esp_http_client_write(client, body, length) != length) ||
            esp_http_client_fetch_headers(client) < 0) {
            esp_http_client_cleanup(client); client = nullptr;
        }
    }
    ~Http() { if (client) { esp_http_client_close(client); esp_http_client_cleanup(client); } }
    bool ok() const { return client && esp_http_client_get_status_code(client) == 200; }
};
bool report(const Settings &settings, const char *id, const char *state, unsigned progress, const char *error = "", bool *gone = nullptr) {
    char path[128], body[192];
    snprintf(path, sizeof(path), "/api/devices/v1/firmware/jobs/%s/status", id);
    snprintf(body, sizeof(body), "{\"status\":\"%s\",\"progress\":%u,\"error\":\"%s\",\"version\":%u}",
             state, progress, error, VEYRA_FIRMWARE_VERSION);
    Http http(settings, path, body);
    if (gone) *gone = http.client && (esp_http_client_get_status_code(http.client) == 409 || esp_http_client_get_status_code(http.client) == 404);
    return http.ok();
}
const char *stringField(cJSON *json, const char *name) {
    auto *field = cJSON_GetObjectItemCaseSensitive(json, name);
    return cJSON_IsString(field) ? field->valuestring : nullptr;
}
bool validId(const char *id) {
    if (!id || strlen(id) != 36) return false;
    for (unsigned i=0; i<36; ++i) {
        if (i==8 || i==13 || i==18 || i==23) { if (id[i]!='-') return false; }
        else if (!((id[i]>='0' && id[i]<='9') || (id[i]>='a' && id[i]<='f'))) return false;
    }
    return true;
}
bool hexBytes(const char *hex, uint8_t *bytes, size_t count) {
    if (!hex || strlen(hex) != count*2) return false;
    for (size_t i=0; i<count; ++i) {
        unsigned value = 0;
        for (size_t j=0; j<2; ++j) {
            char c=hex[i*2+j];
            if (!((c>='0' && c<='9') || (c>='a' && c<='f'))) return false;
            value=value*16+(c<='9' ? c-'0' : c-'a'+10);
        }
        bytes[i]=value;
    }
    return true;
}
bool verify(const char *manifest, const char *signature) {
    uint8_t digest[32], sig[384];
    if (!hexBytes(signature, sig, sizeof(sig))) return false;
    mbedtls_sha256(reinterpret_cast<const uint8_t *>(manifest), strlen(manifest), digest, 0);
    mbedtls_pk_context key; mbedtls_pk_init(&key);
    const char *pem = VEYRA_OTA_PUBLIC_KEY;
    bool ok = mbedtls_pk_parse_public_key(&key, reinterpret_cast<const uint8_t *>(pem), strlen(pem)+1) == 0 &&
              mbedtls_pk_get_type(&key) == MBEDTLS_PK_RSA && mbedtls_pk_get_bitlen(&key) == 3072 &&
              mbedtls_pk_verify(&key, MBEDTLS_MD_SHA256, digest, sizeof(digest), sig, sizeof(sig)) == 0;
    mbedtls_pk_free(&key); return ok;
}
struct Pending { char job[37]{}; unsigned version{}; };
bool savePending(const Pending &pending) {
    Preferences prefs;
    return prefs.begin("veyra-ota", false) && prefs.putBytes("pending", &pending, sizeof(pending)) == sizeof(pending);
}
Pending readPending() {
    Preferences prefs; Pending pending{};
    if (prefs.begin("veyra-ota", true) && prefs.getBytesLength("pending") == sizeof(pending))
        prefs.getBytes("pending", &pending, sizeof(pending));
    pending.job[36] = 0; return pending;
}
void clearPending() { Preferences prefs; if (prefs.begin("veyra-ota", false)) prefs.remove("pending"); }

bool install(const Settings &settings, const char *id, const OtaManifest &manifest, unsigned deadline, const char *&error) {
    const auto *partition = esp_ota_get_next_update_partition(nullptr);
    if (!partition || manifest.size > partition->size || partition == esp_ota_get_running_partition()) { error="storage"; return false; }
    char path[128]; snprintf(path, sizeof(path), "/api/devices/v1/firmware/jobs/%s/image", id);
    Http http(settings, path);
    if (!http.ok() || esp_http_client_get_content_length(http.client) != manifest.size || esp_http_client_is_chunked_response(http.client)) {
        error="download"; return false;
    }
    esp_ota_handle_t handle;
    if (esp_ota_begin(partition, manifest.size, &handle) != ESP_OK) { error="storage"; return false; }
    mbedtls_sha256_context sha; mbedtls_sha256_init(&sha); mbedtls_sha256_starts(&sha, 0);
    uint8_t buffer[4096], digest[32], expected[32]; unsigned received=0, lastProgress=0;
    const uint32_t started=millis();
    bool ok=true;
    while (received < manifest.size) {
        int count=esp_http_client_read(http.client, reinterpret_cast<char *>(buffer), sizeof(buffer));
        if (count<=0 || !otaChunkFits(received, count, manifest.size) || millis()-started > 600000 ||
            time(nullptr) >= deadline || time(nullptr) >= manifest.expires) { error="download"; ok=false; break; }
        if (esp_ota_write(handle, buffer, count) != ESP_OK) { error="image"; ok=false; break; }
        mbedtls_sha256_update(&sha, buffer, count); received+=count;
        unsigned progress=received*100/manifest.size; show("Firmware wird geladen", progress);
        if (progress>=lastProgress+10 && progress<100) {
            lastProgress=progress;
            if (!report(settings, id, "downloading", progress)) { error="download"; ok=false; break; }
        }
        vTaskDelay(1);
    }
    mbedtls_sha256_finish(&sha, digest); mbedtls_sha256_free(&sha);
    if (ok && (!hexBytes(manifest.hash, expected, sizeof(expected)) ||
               !otaTransferComplete(received, manifest.size, esp_http_client_is_complete_data_received(http.client), memcmp(digest, expected, sizeof(digest)) == 0))) {
        error="image"; ok=false;
    }
    if (!ok) { esp_ota_abort(handle); return false; }
    if (esp_ota_end(handle) != ESP_OK) { error="image"; return false; }
    Pending pending{}; strcpy(pending.job, id); pending.version=manifest.version;
    if (!savePending(pending)) { error="storage"; return false; }
    if (!report(settings, id, "rebooting", 100)) { error="download"; clearPending(); return false; }
    if (esp_ota_set_boot_partition(partition) != ESP_OK) { error="image"; clearPending(); return false; }
    show("Firmware geprüft · Neustart"); delay(250); esp_restart(); return true;
}
}
OtaDisplay otaDisplay() {
    portENTER_CRITICAL(&lock);
    if (displayUntil && static_cast<int32_t>(millis() - displayUntil) >= 0) { display = {}; displayUntil = 0; }
    auto copy=display; portEXIT_CRITICAL(&lock); return copy;
}
void otaNetworkAlive() { networkHeartbeat=millis(); }
void otaBootStart() {
    esp_ota_img_states_t state;
    pendingBoot=esp_ota_get_state_partition(esp_ota_get_running_partition(), &state)==ESP_OK && state==ESP_OTA_IMG_PENDING_VERIFY;
    if (pendingBoot) {
        esp_timer_create_args_t args{}; args.callback=bootTimeout; args.name="ota-boot";
        if (esp_timer_create(&args, &bootTimer)!=ESP_OK || esp_timer_start_once(bootTimer, 60000000)!=ESP_OK) bootTimeout(nullptr);
    }
}
void otaBootTick(bool ready) {
    if (!pendingBoot) return;
    if (!ready) bootTimeout(nullptr);
    if (millis()<5000 || !networkHeartbeat.load() || millis()-networkHeartbeat.load()>1000) return;
    const auto settings=savedSettings();
    if (validate(settings)) bootTimeout(nullptr);
    if (esp_ota_mark_app_valid_cancel_rollback()!=ESP_OK) bootTimeout(nullptr);
    pendingBoot=false; esp_timer_stop(bootTimer); esp_timer_delete(bootTimer); bootTimer=nullptr;
    show("Firmware erfolgreich gestartet", 101, true);
}
void otaPoll(const Settings &settings) {
    // The string reference also retains the signed build identity in the binary.
    if (!VEYRA_OTA_PUBLIC_KEY[0] || !buildIdentity[0] || pendingBoot) return;
    const auto pending=readPending();
    if (validId(pending.job)) {
        bool succeeded=pending.version==VEYRA_FIRMWARE_VERSION;
        bool gone = false;
        if (report(settings, pending.job, succeeded ? "succeeded" : "failed", 100, succeeded ? "" : "boot", &gone)) {
            clearPending(); show(succeeded ? "Firmware erfolgreich aktualisiert" : "Update fehlgeschlagen · alte Firmware aktiv", 101, succeeded);
        } else if (gone) { clearPending(); show("Updateauftrag beendet · Status in Veyra prüfen"); }
        else return;
    }
    char body[256]; snprintf(body, sizeof(body), "{\"version\":%u,\"hardware\":\"%s\"}", VEYRA_FIRMWARE_VERSION, VEYRA_OTA_HARDWARE);
    // Force build marker retention without exposing credentials or diagnostics.
    asm volatile("" : : "r"(buildIdentity) : "memory");
    char response[2048]{};
    {
        Http http(settings, "/api/devices/v1/firmware/poll", body);
        if (!http.ok()) return;
        int n=esp_http_client_read_response(http.client, response, sizeof(response)-1);
        if (n<=0 || n>=int(sizeof(response)-1) || !esp_http_client_is_complete_data_received(http.client)) return;
    }
    cJSON *root=cJSON_Parse(response), *job=cJSON_GetObjectItemCaseSensitive(root, "job");
    if (!cJSON_IsObject(job)) { cJSON_Delete(root); return; }
    const char *id=stringField(job,"id"), *state=stringField(job,"status");
    const char *manifest=stringField(job,"manifest"), *signature=stringField(job,"signature");
    auto *expires=cJSON_GetObjectItemCaseSensitive(job,"expires_at");
    if (!validId(id) || !state) { cJSON_Delete(root); return; }
    if (strcmp(state,"queued")) {
        report(settings,id,"failed",100,"interrupted"); cJSON_Delete(root); return;
    }
    OtaManifest parsed; const auto *slot=esp_ota_get_next_update_partition(nullptr);
    const char *error="manifest";
    bool ok=slot && cJSON_IsNumber(expires) && expires->valuedouble>time(nullptr) && expires->valuedouble<=4294967295.0 &&
        parseOtaManifest(manifest, VEYRA_OTA_HARDWARE, VEYRA_FIRMWARE_VERSION, time(nullptr), slot->size, parsed);
    if (ok && !verify(manifest,signature)) { ok=false; error="signature"; }
    if (ok) {
        if (!report(settings,id,"downloading",0)) { cJSON_Delete(root); return; }
        ok=install(settings,id,parsed,static_cast<unsigned>(expires->valuedouble),error);
    }
    if (!ok) { report(settings,id,"failed",100,error); show("Firmwareupdate fehlgeschlagen · Veyra prüfen"); }
    cJSON_Delete(root);
}
}
#else
namespace veyra {
void otaPoll(const Settings &) {}
void otaBootStart() {}
void otaBootTick(bool) {}
void otaNetworkAlive() {}
}
#endif
