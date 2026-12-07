# Verifikation Meilenstein 4.2

Ausgeführt am 7. Dezember 2026 auf dem Arbeitsrechner. Es gab keinen Zugriff auf Waveshare-Hardware oder Loki; Hardwareprüfungen stehen in [pairing.md](pairing.md).

| Prüfung | Ergebnis |
| --- | --- |
| `python -m unittest discover -s tests -v` | 23 Tests bestanden, inklusive Migration 005, Ablauf, einmaliger Schlüsselabholung, Parallelzugriff und Wiederkopplung. |
| `python tests/pairing_browser_smoke.py` | Temporäre HTTPS-CA akzeptiert, unbekannte CA abgewiesen. Browserkopplung bei 390, 800 und 1440 px; Geräteschlüssel authentifiziert den Geräte-API-Test; Wiederholung scheitert. |
| `node --check static/app.js`; `git diff --check` | Erfolgreich. |
| `pio run -d firmware -e waveshare_lcd7 -e waveshare_lcd7_demo` | Beide Images erfolgreich. Produktion: statisches RAM 50.084/327.680 B (15,3 %), Flash 1.757.978/6.553.600 B (26,8 %). Demo: RAM 47.284 B (14,4 %), Flash 1.530.170 B (23,3 %). Dynamische TLS-/WiFi-Allokationen und Task-Stack werden dadurch nicht erfasst. |
| Host-LVGL und Setup-Protokoll | 2 Tests bestanden. LVGL-Pool nach Navigation stabil 43.136 B frei (Minimum 40 KiB). QR-Code im Demo-Frame mit ZXing++ korrekt dekodiert. |
| Docker/PostgreSQL 17 | Lokal nicht ausführbar: Docker CLI fehlt. Ergebnis der CI-Suite im PR abwarten. |
| Physischer ESP32-S3 | Nicht geprüft. Hardwareprüfungen sind in [pairing.md](pairing.md) benannt. |

Die Parallelabholung erzeugt atomar höchstens einen Geräteschlüssel. Browserintegration belegt, dass Abholgeheimnis und Geräteschlüssel nicht in URL oder DOM der Verwaltungsseite auftauchen.
