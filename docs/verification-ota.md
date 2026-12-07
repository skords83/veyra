> Historisches Prüfprotokoll der OTA-Einführung. Der Proxy-Auth-Vertrag wurde durch interne Sitzungen ersetzt; aktuelle Prüfung und Umstellung: [authentication.md](authentication.md).

# OTA-Prüfprotokoll — 07.12.2026

Lokales Repository, Branch `feature/firmware-ota`. Keine Verbindung zur produktiven Instanz, kein Deployment, kein Flashvorgang. Alle Testschlüssel waren ausschließlich temporär; der generierte private Testschlüssel und der lokal eingebundene Test-Prüfschlüssel wurden anschließend entfernt. Der abschließende normale Build ist wieder ohne produktiven Prüfschlüssel und daher OTA-gesperrt.

## Ausgeführt

| Kommando / Prüfung | Ergebnis |
| --- | --- |
| `.venv/bin/python -m unittest discover -s tests -p 'test_*.py'` | **31 Tests bestanden**, SQLite |
| `pio run -d firmware -e waveshare_lcd7 -e waveshare_lcd7_demo` mit temporärem öffentlichen Testschlüssel | **Beide Builds erfolgreich**, Arduino-ESP32 3.2.1 / LVGL 9.3.0 |
| `pio run -d firmware -e waveshare_lcd7` nach letzter OTA-Statusänderung, mit Testschlüssel | **Erfolgreich**, tatsächliche `firmware.bin`: **1.776.960 Byte**, Slot: 8.323.072 Byte |
| `package_ota.py pack` und `unpack_package()` mit diesem echten Build und temporärem RSA-3072-Schlüssel | **Erfolgreich**: Buildkennung, passender eingebetteter Schlüssel, Imageformat, Größe, Hash und Signatur verifiziert |
| `pio run -d firmware -e waveshare_lcd7` nach Entfernen des Test-Prüfschlüssels | **Erfolgreich**, OTA standardmäßig deaktiviert |
| `cmake -S firmware/tests/host -B /tmp/veyra-ota-host` / `cmake --build /tmp/veyra-ota-host -j 4` / `ctest --test-dir /tmp/veyra-ota-host --output-on-failure` | **3/3 bestanden**: Displaygeometrie, Setup-Protokoll, OTA-Protokoll |
| `.venv/bin/python firmware/scripts/generate_geometry.py --check` | **Bestanden**, vorhandene Geometrie-/Fontassets unverändert |
| `VEYRA_CHROMIUM_PATH=/usr/bin/chromium .venv/bin/python tests/firmware_browser_smoke.py` | **Bestanden** bei 390, 800 und 1440 px, Chromium gegen isoliertes echtes FastAPI/SQLite über Playwright-Routing |
| `node --check static/app.js` / `git diff --check` | **Bestanden** |

Die Firmwarebuilds enthalten bestehende Warnungen aus ESP32 Display Panel und der Toolchain (u. a. fehlende Strukturinitialisierungen und GNU-stack-Notiz). Kein Buildfehler. Keine Behauptung über Laufzeit-Heapreserve aufgrund statischer RAM-Angaben.

## Abgedeckte Fälle

- Administrativer Zugriff ohne Proxy-Token, mit Geräteschlüssel, falschem/fehlendem Origin, fremdem Fetch-Site-Header oder fehlender Proxy-Identität wird verweigert; unvollständige Konfiguration bleibt gesperrt.
- Upload: falscher Signierschlüssel, ungültiges Image, falsche Hardware/Buildversion, Hashfehler, abgelaufenes Paket, übergroßes Paket sowie abgeschnittene/verlängerte Datei werden abgewiesen.
- Versionskollision, Downgrade, gleichzeitige Freigaben, doppelter aktiver Auftrag, Abbruch, Ablaufzeit, unzulässige Statusübergänge und rückläufiger Fortschritt.
- Fremdes Gerät kann Auftrag weder sehen, herunterladen noch verändern. Widerrufene Geräteschlüssel werden abgelehnt.
- Unterbrochener Ablauf wird als fehlgeschlagen beendet; explizite erneute Freigabe ist möglich. Bootfehler und wiederholte Erfolgsmeldungen sind abgedeckt.
- Download-Abschlusslogik im Firmware-Hosttest: frühes EOF, unvollständige HTTP-Übertragung, falscher Digest, Größenüberlauf; nur vollständige passende Daten erfüllen die Abschlussbedingung. Das ist **kein** realer TLS-/Flash-Abbruchtest.
- Unveränderte Geräteschlüssel in der Backenddatenbank nach dem Updateablauf; Partitionstest bestätigt identischen NVS-Bereich und zwei überlappungsfreie Slots innerhalb 16 MiB. Das ist **kein** physischer NVS-Erhaltungstest.
- Browser: echtes Paket hochladen, gezielt freigeben, Fortschritt, Neustart/Erfolg, installierte Version, gesperrte Verwaltung und kein horizontaler Overflow. Mobile Darstellung zusätzlich per Screenshot betrachtet.

## Nicht durchgeführt / vor Freigabe erforderlich

- **PostgreSQL 17 lokal:** Docker/PostgreSQL sind in dieser Umgebung nicht verfügbar. Der vorhandene PR-CI-Workflow führt dieselben Backendtests gegen PostgreSQL aus und erhält dafür auch die Partitionstabellen-Testdatei. Ergebnis erst nach dem tatsächlichen CI-Lauf bewerten.
- **Physisches Waveshare:** Flashgröße und aktuelle Partitionstabelle auslesen; USB-Migration; WLAN/Server/Geräteschlüssel vor/nach Migration und OTA vergleichen; reales Update Version 1 → 2.
- **Fehler auf Hardware:** WLAN-/HTTPS-Abbruch während Download, Stromausfall während Erase/Write/Bootzielwechsel/Selbstprüfung, korrupte und falsch signierte Pakete, fehlgeschlagene Display-/Netzwerk-/NVS-Prüfung, Boot-Rollback, Wiederverbindung nach Offline-Neustart und ausstehende Statusmeldungen.
- **Ressourcen/Anzeige:** TLS- und Flashlast bei laufendem RGB-Panel/Touch, Heap/Stack, Watchdogs, längerer Betrieb, UI-Einstellungen während Download.
- **Infrastruktur:** konkreter Loki-Proxy, vollständiger Schutz des Browserzugangs, Headerbereinigung, direkte Port-Erreichbarkeit, TLS-Vertrauenskette und vertrauenswürdige Forwarded-IPs. Produktiver Signierschlüssel ist noch bereitzustellen.

Der Stand ist zur Codeprüfung vorbereitet. Die Hardware- und Infrastrukturabnahme bleibt offen.
