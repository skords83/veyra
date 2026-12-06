#include "connection.hpp"

#include <Arduino.h>
#include <Preferences.h>
#include <atomic>
#include <cctype>
#include <cstring>

#ifndef VEYRA_DEMO
#include <WiFi.h>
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
    esp_http_client_cleanup(client);
    return result;
}

void connectionTask(void *) {
    Settings active{};
    bool hadWifi = false;
    uint32_t wifiStarted = 0;
    uint32_t lastProbe = 0;

    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(false);

    for (;;) {
        Settings next{};
        if (xQueueReceive(requests, &next, pdMS_TO_TICKS(250)) == pdTRUE) {
            const bool sameNetwork = strcmp(active.ssid, next.ssid) == 0 &&
                                     strcmp(active.password, next.password) == 0;
            active = next;
            hadWifi = false;
            if (!sameNetwork || WiFi.status() != WL_CONNECTED) {
                state = ConnectionState::Joining;
                WiFi.disconnect();
                WiFi.begin(active.ssid, active.password);
                wifiStarted = millis();
            } else {
                state = ConnectionState::Checking;
            }
        }
        if (!active.ssid[0]) continue;

        const uint32_t now = millis();
        if (WiFi.status() != WL_CONNECTED) {
            if (hadWifi) {
                hadWifi = false;
                wifiStarted = now;
                state = ConnectionState::Joining;
                WiFi.reconnect();
            } else if (now - wifiStarted >= wifiTimeoutMs) {
                state = ConnectionState::WifiUnavailable;
                WiFi.reconnect();
                wifiStarted = now;
            }
            continue;
        }
        if (!hadWifi) {
            hadWifi = true;
            configTime(0, 0, "pool.ntp.org");
            lastProbe = now - probeIntervalMs;
        }
        if (time(nullptr) < 1735689600) {
            state = ConnectionState::WaitingForClock;
            continue;
        }
        if (now - lastProbe >= probeIntervalMs) {
            // Periodic checks keep the last status visible while TLS runs.
            if (state != ConnectionState::Online) state = ConnectionState::Checking;
            const auto result = checkBackend(active);
            if (uxQueueMessagesWaiting(requests) == 0) state = result;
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
    if (!requests || xTaskCreate(connectionTask, "veyra-net", 8192, nullptr, 2, nullptr) != pdPASS) {
        if (requests) vQueueDelete(requests);
        requests = nullptr;
        state = ConnectionState::StartError;
        return false;
    }
    const Settings settings = savedSettings();
    if (!validate(settings)) {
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
    Preferences prefs;
    if (!prefs.begin(storageNamespace, false) ||
        prefs.putBytes(storageKey, &settings, sizeof(settings)) != sizeof(settings)) {
        state = ConnectionState::StorageError;
        return false;
    }
    state = ConnectionState::Checking;
    xQueueOverwrite(requests, &settings);
#endif
    return true;
}

ConnectionState connectionState() {
    return state.load();
}

const char *statusText(ConnectionState value) {
    switch (value) {
        case ConnectionState::Unconfigured: return "Bitte WLAN und Server einrichten";
        case ConnectionState::Joining: return "WLAN wird verbunden …";
        case ConnectionState::WifiUnavailable: return "WLAN nicht erreichbar · Daten prüfen";
        case ConnectionState::WaitingForClock: return "Warte auf Uhrzeit für TLS · NTP prüfen";
        case ConnectionState::Checking: return "Verbindung zu Veyra wird geprüft …";
        case ConnectionState::Online: return "Mit Veyra verbunden";
        case ConnectionState::Unauthorized: return "Geräteschlüssel wurde abgelehnt";
        case ConnectionState::ServerUnavailable: return "Server nicht erreichbar · Adresse und TLS prüfen";
        case ConnectionState::UnexpectedResponse: return "Geräte-API liefert unerwartete Antwort";
        case ConnectionState::Demo: return "Demo · Test simuliert den Verbindungsstatus";
        case ConnectionState::StorageError: return "Einstellungen konnten nicht gespeichert werden";
        case ConnectionState::StartError: return "Netzwerkdienst konnte nicht gestartet werden";
    }
    return "";
}
}
