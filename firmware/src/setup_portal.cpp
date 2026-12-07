#include "setup_portal.hpp"
#ifndef VEYRA_DEMO
#include <esp_random.h>
#include "setup_protocol.hpp"
namespace veyra {
namespace {
void randomHex(char *out, size_t bytes) {
    constexpr char hex[] = "0123456789abcdef";
    for (size_t i = 0; i < bytes; ++i) {
        uint8_t value; esp_fill_random(&value, 1);
        out[2*i] = hex[value >> 4]; out[2*i+1] = hex[value & 15];
    }
    out[bytes*2] = 0;
}
}
bool SetupPortal::start(SetupInfo &info) {
    stop();
    WiFi.mode(WIFI_AP_STA); // Radio entropy is available before generating secrets.
    randomHex(info.password, 12);
    randomHex(nonce, 16);
    snprintf(info.ssid, sizeof(info.ssid), "Veyra-%.6s", nonce);
    if (!WiFi.softAP(info.ssid, info.password, 1, false, 1)) return false;
    server.begin(); started = millis(); running = true;
    return true;
}
void SetupPortal::stop() {
    if (!running) return;
    server.end(); WiFi.softAPdisconnect(true); WiFi.mode(WIFI_STA);
    running = false; memset(nonce, 0, sizeof(nonce));
}
bool SetupPortal::poll(Settings &settings) {
    if (!running) return false;
    if (millis() - started >= 600000) { stop(); return false; }
    auto client = server.accept();
    if (!client) return false;
    char request[3073]{};
    size_t size = 0, target = 0;
    const uint32_t deadline = millis();
    bool complete = false;
    while (millis() - deadline < 1000 && client.connected()) {
        while (client.available() && size < sizeof(request)-1) {
            request[size++] = char(client.read());
            if (!target) {
                auto *end = strstr(request, "\r\n\r\n");
                if (end) {
                    const size_t header = end + 4 - request;
                    const int length = portalContentLength(request, header);
                    if (length < 0 || header + size_t(length) >= sizeof(request)) goto done;
                    target = header + length;
                }
            }
            if (target && size == target) { complete = true; goto done; }
        }
        if (size == sizeof(request)-1) break;
        delay(1);
    }
done:
    bool accepted = false;
    String body;
    int status = 400;
    if (complete && strncmp(request, "GET / HTTP/1.", 13) == 0) {
        status = 200;
        body = "<!doctype html><meta name='viewport' content='width=device-width'><title>Veyra WLAN</title>"
               "<h1>Veyra einrichten</h1><form method='post' action='/configure'>"
               "<input type='hidden' name='token' value='";
        body += nonce;
        body += "'><p><label>WLAN-SSID <input name='ssid' maxlength='32' required></label></p>"
                "<p><label>WLAN-Passwort <input name='password' type='password' maxlength='64'></label></p>"
                "<p><label>Veyra-Adresse <input name='server' type='url' placeholder='https://veyra.example.org' maxlength='191' required></label></p>"
                "<button>Verbinden</button></form><p>Status am Display prüfen. Dieser Zugang endet nach zehn Minuten.</p>";
    } else if (complete && strncmp(request, "POST /configure HTTP/1.", 22) == 0) {
        auto *content = strstr(request, "\r\n\r\n") + 4;
        char token[33]{};
        Settings candidate{};
        if (portalField(content, "token", token, sizeof(token)) && strcmp(token, nonce) == 0 &&
            portalField(content, "ssid", candidate.ssid, sizeof(candidate.ssid)) &&
            portalField(content, "password", candidate.password, sizeof(candidate.password)) &&
            portalField(content, "server", candidate.server, sizeof(candidate.server))) {
            // validate also validates origin syntax; placeholder is never persisted.
            strcpy(candidate.key, "validation");
            if (!validate(candidate)) {
                candidate.key[0] = 0; settings = candidate; accepted = true; status = 200;
                body = "Verbindung wird geprüft. Bitte Status am Display beachten. Bei Erfolg endet der Einrichtungszugang.";
            }
        }
    }
    if (!body.length()) body = "Ungültige Anfrage. Einrichtungsseite neu öffnen.";
    client.printf("HTTP/1.1 %d %s\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'; form-action 'self'; frame-ancestors 'none'\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\nContent-Length: %u\r\n\r\n", status, status == 200 ? "OK" : "Bad Request", unsigned(body.length()));
    client.print(body); client.stop();
    return accepted;
}
}
#endif
