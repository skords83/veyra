#include "connection.hpp"
#include "ota.hpp"
#include "setup_portal.hpp"

#include <Arduino.h>
#include <Preferences.h>
#include <atomic>
#include <cctype>
#include <cstring>

#ifndef VEYRA_DEMO
#include <WiFi.h>
#include <cJSON.h>
#include <esp_crt_bundle.h>
#include <esp_http_client.h>
#include <freertos/queue.h>
#if __has_include("veyra_local_ca.hpp")
#include "veyra_local_ca.hpp"
#endif
#endif

namespace veyra {
namespace {
std::atomic<ConnectionState> state{ConnectionState::Unconfigured};
std::atomic<bool> setupRequested{false};
SetupInfo info{};
portMUX_TYPE infoLock = portMUX_INITIALIZER_UNLOCKED;
void publish(const SetupInfo &next) {
    portENTER_CRITICAL(&infoLock); info = next; portEXIT_CRITICAL(&infoLock);
}

bool validOrigin(const char *url) {
    constexpr char scheme[] = "https://";
    if (strncmp(url, scheme, sizeof(scheme) - 1) != 0) return false;

    const char *host = url + sizeof(scheme) - 1;
    const char *end = host;
    while (isalnum(static_cast<unsigned char>(*end)) || *end == '.' || *end == '-') {
        ++end;
    }
    if (end == host || host[0] == '.' || end[-1] == '.') return false;

    if (*end == ':') {
        unsigned port = 0;
        ++end;
        while (isdigit(static_cast<unsigned char>(*end))) {
            port = port * 10 + (*end++ - '0');
            if (port > 65535) return false;
        }
        if (port == 0) return false;
    }
    return *end == '\0' || strcmp(end, "/") == 0;
}

#ifndef VEYRA_DEMO
constexpr char storageNamespace[] = "veyra";
constexpr char storageKey[] = "connection-v1";
QueueHandle_t requests;
constexpr uint32_t wifiTimeoutMs = 15000;
constexpr uint32_t probeIntervalMs = 30000;

bool persist(const Settings &settings) {
    Preferences prefs;
    if (!prefs.begin(storageNamespace, false) ||
        prefs.putBytes(storageKey, &settings, sizeof(settings)) != sizeof(settings)) {
        state = ConnectionState::StorageError;
        return false;
    }
    return true;
}

// One bounded response buffer, shared only by the single network task.
char responseBody[768];
int pairingRequest(const Settings &settings, const char *path, const char *token = nullptr) {
    String url(settings.server);
    if (url.endsWith("/")) url.remove(url.length()-1);
    url += path;
    esp_http_client_config_t config{};
    config.url = url.c_str(); config.timeout_ms = 4000;
    config.disable_auto_redirect = true;
    config.method = HTTP_METHOD_POST;
#ifdef VEYRA_LOCAL_ROOT_CA
    config.cert_pem = VEYRA_LOCAL_ROOT_CA;
#else
    config.crt_bundle_attach = esp_crt_bundle_attach;
#endif
    auto client = esp_http_client_init(&config);
    if (!client) { state = ConnectionState::ServerUnavailable; return -1; }
    if (token) {
        String auth = String("Bearer ") + token;
        esp_http_client_set_header(client, "Authorization", auth.c_str());
    }
    int result = -1;
    memset(responseBody, 0, sizeof(responseBody));
    if (esp_http_client_open(client, 0) == ESP_OK && esp_http_client_fetch_headers(client) >= 0) {
        const int length = esp_http_client_read_response(client, responseBody, sizeof(responseBody)-1);
        if (length >= 0 && length < int(sizeof(responseBody)-1) && esp_http_client_is_complete_data_received(client))
            result = esp_http_client_get_status_code(client);
        else state = ConnectionState::UnexpectedResponse;
    } else {
        int tlsError = 0, flags = 0;
        esp_http_client_get_and_clear_last_tls_error(client, &tlsError, &flags);
        state = (tlsError || flags) ? ConnectionState::TlsError : ConnectionState::ServerUnavailable;
    }
    esp_http_client_close(client); esp_http_client_cleanup(client);
    return result;
}
bool jsonString(cJSON *json, const char *key, char *out, size_t capacity) {
    auto *item = cJSON_GetObjectItemCaseSensitive(json, key);
    if (!cJSON_IsString(item) || !item->valuestring || !item->valuestring[0] || strlen(item->valuestring) >= capacity) return false;
    strcpy(out, item->valuestring); return true;
}

ConnectionState checkBackend(const Settings &settings) {
    // A read-only request for a reserved nil UUID exercises authentication.
    String url(settings.server);
    if (url.endsWith("/")) url.remove(url.length() - 1);
    url += "/api/devices/v1/measurements/00000000-0000-0000-0000-000000000000";

    esp_http_client_config_t config{};
    config.url = url.c_str();
    config.timeout_ms = 4000;
    config.disable_auto_redirect = true;
#ifdef VEYRA_LOCAL_ROOT_CA
    config.cert_pem = VEYRA_LOCAL_ROOT_CA;
#else
    config.crt_bundle_attach = esp_crt_bundle_attach;
#endif

    auto client = esp_http_client_init(&config);
    if (!client) return ConnectionState::ServerUnavailable;

    String authorization = String("Bearer ") + settings.key;
    ConnectionState result = ConnectionState::ServerUnavailable;
    if (esp_http_client_set_header(client, "Authorization", authorization.c_str()) == ESP_OK &&
        esp_http_client_open(client, 0) == ESP_OK) {
        const auto length = esp_http_client_fetch_headers(client);
        const int status = esp_http_client_get_status_code(client);
        if (length >= 0) {
            if (status == 401 || status == 403) {
                result = ConnectionState::Unauthorized;
            } else if (status == 404) {
                constexpr char expected[] = "{\"detail\":\"Messung nicht gefunden\"}";
                char body[sizeof(expected)]{};
                // Read one extra byte so a matching prefix cannot count as success.
                const int size = esp_http_client_read_response(client, body, sizeof(body));
                result = size == sizeof(expected) - 1 &&
                         memcmp(body, expected, sizeof(expected) - 1) == 0 &&
                         esp_http_client_is_complete_data_received(client)
                    ? ConnectionState::Online : ConnectionState::UnexpectedResponse;
            } else if (status < 500) {
                result = ConnectionState::UnexpectedResponse;
            }
        }
        esp_http_client_close(client);
    }
    if (result == ConnectionState::ServerUnavailable) {
        int tlsError = 0, flags = 0;
        esp_http_client_get_and_clear_last_tls_error(client, &tlsError, &flags);
        if (tlsError || flags) result = ConnectionState::TlsError;
    }
    esp_http_client_cleanup(client);
    return result;
}

void connectionTask(void *) {
    Settings active{};
    SetupInfo display{};
    SetupPortal portal;
    char token[44]{};
    bool hadWifi = false, pairingStarted = false, storeOnJoin = false;
    uint32_t wifiStarted = 0, lastProbe = 0, pairingAt = 0, lastPoll = 0;

    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(false);
    if (!savedSettings().ssid[0]) setupRequested = true;

    for (;;) {
        otaNetworkAlive();
        if (setupRequested.exchange(false)) {
            memset(token, 0, sizeof(token)); pairingStarted = false;
            active = {}; hadWifi = false; storeOnJoin = false;
            WiFi.disconnect();
            display = {};
            state = portal.start(display) ? ConnectionState::SetupAP : ConnectionState::StartError;
            publish(display);
        }
        Settings next{};
        bool received = xQueueReceive(requests, &next, pdMS_TO_TICKS(100)) == pdTRUE;
        if (portal.poll(next)) { received = true; storeOnJoin = true; }
        if (!portal.active() && display.ssid[0]) {
            display.ssid[0] = display.password[0] = 0; publish(display);
            if (!active.ssid[0]) state = ConnectionState::Unconfigured;
        }
        if (received) {
            const bool sameNetwork = strcmp(active.ssid, next.ssid) == 0 &&
                                     strcmp(active.password, next.password) == 0;
            active = next;
            memset(token, 0, sizeof(token)); pairingStarted = false;
            display.code[0] = display.url[0] = 0; publish(display);
            hadWifi = false;
            if (!sameNetwork || WiFi.status() != WL_CONNECTED) {
                state = ConnectionState::Joining;
                WiFi.disconnect(); WiFi.begin(active.ssid, active.password);
                wifiStarted = millis();
            } else state = ConnectionState::Checking;
        }
        if (!active.ssid[0]) continue;
        const uint32_t now = millis();
        if (WiFi.status() != WL_CONNECTED) {
            display.ip[0] = 0; publish(display);
            if (hadWifi || now - wifiStarted >= wifiTimeoutMs) {
                state = hadWifi ? ConnectionState::Joining : ConnectionState::WifiUnavailable;
                hadWifi = false; WiFi.reconnect(); wifiStarted = now;
            }
            continue;
        }
        if (!hadWifi) {
            hadWifi = true;
            snprintf(display.ip, sizeof(display.ip), "%s", WiFi.localIP().toString().c_str());
            if (storeOnJoin) {
                if (!persist(active)) { active = {}; continue; }
                storeOnJoin = false;
            }
            portal.stop(); display.ssid[0] = display.password[0] = 0; publish(display);
            configTime(0, 0, "pool.ntp.org");
            lastProbe = now - probeIntervalMs;
        }
        if (time(nullptr) < 1735689600) {
            state = ConnectionState::WaitingForClock; continue;
        }
        if (!active.key[0]) {
            if (!pairingStarted) {
                // A failed start needs explicit retry; never fill server capacity in a loop.
                pairingStarted = true; pairingAt = now; lastPoll = now;
                int result = pairingRequest(active, "/api/pairing/v1/requests");
                if (result == 201) {
                    auto *json = cJSON_Parse(responseBody);
                    bool ok = jsonString(json, "code", display.code, sizeof(display.code)) &&
                              jsonString(json, "token", token, sizeof(token)) && strlen(token) == 43 && strlen(display.code) == 8;
                    cJSON_Delete(json);
                    if (ok) {
                        String origin(active.server); if (origin.endsWith("/")) origin.remove(origin.length()-1);
                        snprintf(display.url, sizeof(display.url), "%s/#einstellungen/geraete/koppeln/%s", origin.c_str(), display.code);
                        state = ConnectionState::Pairing; publish(display);
                    } else { token[0] = 0; state = ConnectionState::UnexpectedResponse; }
                } else if (result >= 0) state = ConnectionState::ServerUnavailable;
                memset(responseBody, 0, sizeof(responseBody));
            }
            if (now - pairingAt >= 300000) {
                token[0] = 0; display.code[0] = display.url[0] = 0; publish(display);
                state = ConnectionState::PairingExpired;
            }
            if (token[0] && now - lastPoll >= 5000) {
                lastPoll = now;
                const int result = pairingRequest(active, "/api/pairing/v1/claim", token);
                if (result == 200) {
                    auto *json = cJSON_Parse(responseBody);
                    bool ok = jsonString(json, "api_key", active.key, sizeof(active.key)) && !validate(active);
                    cJSON_Delete(json); memset(token, 0, sizeof(token));
                    display.code[0] = display.url[0] = 0; publish(display);
                    if (ok && persist(active)) {
                        state = checkBackend(active); lastProbe = millis();
                    } else {
                        active.key[0] = 0;
                        if (ok) active = {}; // Preserve StorageError until explicit retry.
                        else state = ConnectionState::UnexpectedResponse;
                    }
                } else if (result == 410 || result == 401 || result == 403) {
                    token[0] = 0; display.code[0] = display.url[0] = 0; publish(display);
                    state = result == 410 ? ConnectionState::PairingExpired : ConnectionState::Unauthorized;
                } else if (result == 202) state = ConnectionState::Pairing;
                else if (result >= 0) state = ConnectionState::ServerUnavailable;
                memset(responseBody, 0, sizeof(responseBody));
            }
            continue;
        }
        if (now - lastProbe >= probeIntervalMs) {
            if (state != ConnectionState::Online) state = ConnectionState::Checking;
            const auto result = checkBackend(active);
            if (uxQueueMessagesWaiting(requests) == 0) state = result;
            if (result == ConnectionState::Online) otaPoll(active);
            lastProbe = millis();
        }
    }
}
#endif
}

const char *validate(const Settings &settings) {
    if (!settings.ssid[0]) return "WLAN-Name fehlt.";
    const size_t length = strlen(settings.password);
    if (length && length < 8) return "WLAN-Passwort ist zu kurz.";
    if (!validOrigin(settings.server)) return "Serveradresse als https://hostname eingeben.";
    if (!settings.key[0]) return "Geräteschlüssel fehlt.";
    for (const unsigned char *c = reinterpret_cast<const unsigned char *>(settings.key); *c; ++c) {
        if (*c <= ' ' || *c > '~') return "Geräteschlüssel enthält ungültige Zeichen.";
    }
    return nullptr;
}

Settings savedSettings() {
    Settings settings{};
#ifndef VEYRA_DEMO
    Preferences prefs;
    if (prefs.begin(storageNamespace, true)) {
        if (prefs.getBytes(storageKey, &settings, sizeof(settings)) != sizeof(settings)) return {};
    }
    settings.ssid[sizeof(settings.ssid) - 1] = '\0';
    settings.password[sizeof(settings.password) - 1] = '\0';
    settings.server[sizeof(settings.server) - 1] = '\0';
    settings.key[sizeof(settings.key) - 1] = '\0';
#endif
    return settings;
}

bool startConnection() {
#ifdef VEYRA_DEMO
    state = ConnectionState::Demo;
#else
    requests = xQueueCreate(1, sizeof(Settings));
    if (!requests || xTaskCreate(connectionTask, "veyra-net", 12288, nullptr, 2, nullptr) != pdPASS) {
        if (requests) vQueueDelete(requests);
        requests = nullptr;
        state = ConnectionState::StartError;
        return false;
    }
    const Settings settings = savedSettings();
    Settings check = settings;
    if (!check.key[0]) strcpy(check.key, "validation");
    if (!validate(check)) {
        state = ConnectionState::Joining;
        xQueueOverwrite(requests, &settings);
    }
#endif
    return true;
}

bool saveAndTest(const Settings &settings) {
#ifdef VEYRA_DEMO
    (void)settings;
    if (state == ConnectionState::Demo) state = ConnectionState::Online;
    else if (state == ConnectionState::Online) state = ConnectionState::Unauthorized;
    else if (state == ConnectionState::Unauthorized) state = ConnectionState::WifiUnavailable;
    else state = ConnectionState::Online;
#else
    if (!requests || validate(settings)) return false;
    if (!persist(settings)) return false;
    state = ConnectionState::Checking;
    xQueueOverwrite(requests, &settings);
#endif
    return true;
}

ConnectionState connectionState() {
    return state.load();
}

SetupInfo setupInfo() {
    portENTER_CRITICAL(&infoLock); SetupInfo copy = info; portEXIT_CRITICAL(&infoLock);
    return copy;
}
void startWifiSetup() {
#ifdef VEYRA_DEMO
    SetupInfo demo{}; strcpy(demo.ssid, "Veyra-Demo"); strcpy(demo.password, "Demo-ohne-Netzwerk");
    publish(demo); state = ConnectionState::SetupAP;
#else
    setupRequested = true;
#endif
}
bool beginPairing(const Settings &settings) {
#ifdef VEYRA_DEMO
    (void)settings;
    SetupInfo demo{}; strcpy(demo.code, "DEMO2345");
    strcpy(demo.url, "https://example.org/#einstellungen/geraete/koppeln/DEMO2345");
    publish(demo); state = ConnectionState::Pairing;
    return true;
#else
    Settings next = settings; strcpy(next.key, "validation");
    if (!requests || validate(next)) return false;
    next.key[0] = 0;
    // Keep the old credential in NVS until a new grant has been saved successfully.
    xQueueOverwrite(requests, &next);
    return true;
#endif
}
const char *statusText(ConnectionState value) {
    switch (value) {
        case ConnectionState::SetupAP: return "WLAN-Einrichtung · Zugang für zehn Minuten";
        case ConnectionState::Pairing: return "Code in Veyra bestätigen · fünf Minuten gültig";
        case ConnectionState::PairingExpired: return "Kopplung abgelaufen · bitte neu starten";
        case ConnectionState::TlsError: return "TLS-Prüfung fehlgeschlagen · Zertifikat prüfen";
        case ConnectionState::Unconfigured: return "Bitte WLAN und Server einrichten";
        case ConnectionState::Joining: return "WLAN wird verbunden …";
        case ConnectionState::WifiUnavailable: return "WLAN nicht erreichbar · Daten prüfen";
        case ConnectionState::WaitingForClock: return "Warte auf Uhrzeit für TLS · NTP prüfen";
        case ConnectionState::Checking: return "Verbindung zu Veyra wird geprüft …";
        case ConnectionState::Online: return "Mit Veyra verbunden";
        case ConnectionState::Unauthorized: return "Geräteschlüssel wurde abgelehnt";
        case ConnectionState::ServerUnavailable: return "Server nicht erreichbar · Adresse prüfen";
        case ConnectionState::UnexpectedResponse: return "Geräte-API liefert unerwartete Antwort";
        case ConnectionState::Demo: return "Demo · Test simuliert den Verbindungsstatus";
        case ConnectionState::StorageError: return "Einstellungen konnten nicht gespeichert werden";
        case ConnectionState::StartError: return "Netzwerkdienst konnte nicht gestartet werden";
    }
    return "";
}
}
