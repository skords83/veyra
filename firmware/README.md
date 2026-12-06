# Veyra-Firmware für die Filamentwaage

Ziel ist das Waveshare ESP32-S3-Touch-LCD-7 mit 800 × 480 Pixeln, 16 MB Flash und 8 MB Octal-PSRAM. Die Startansicht zeigt die Verbindung zu Veyra und Platzhalter für NFC und Gewicht. Für 4.1 genügt das Displayboard mit 5-V-Versorgung.

## Architektur und Referenzen

| Modul | Aufgabe |
| --- | --- |
| `display.cpp` | Initialisiert RGB565-Panel, Hintergrundbeleuchtung und GT911 über Espressifs Waveshare-Boardprofil. Es liefert die Touch-Ereignisse an LVGL und kopiert die geänderten Streifen in den RGB-Framebuffer. |
| `ui.cpp` | Rendert Startansicht, Einstellungen und Touch-Tastatur nativ in 800 × 480. Die Farben folgen der Veyra-Weboberfläche. |
| `connection.cpp` | Verwaltet WLAN, TLS und den authentifizierten Verbindungstest in einer FreeRTOS-Task. Übergibt Status über einen atomaren Wert. Speichert die vier Einstellungen gemeinsam als versionierten NVS-Datensatz. |
| `main.cpp` | Startet die Module und führt den LVGL-Timer im Arduino-Hauptloop aus. |

Waveshares Arduino-Demo verwendet **ESP32 Display Panel** mit einem konkreten Profil für dieses Board. Deshalb kombiniert Veyra PlatformIO mit Arduino-ESP32 3.2.1 auf ESP-IDF 5.4.0. Das Profil liefert RGB-Timing und Pinbelegung, GT911-Reset-Sequenz und Ansteuerung des CH422G. Der LVGL-Pool (96 KiB) und der 32-Zeilen-Zeichenpuffer (50 KiB) liegen ebenso wie der RGB-Framebuffer (750 KiB) im PSRAM. Der RGB-Treiber nutzt zwei 10-Zeilen-Bounce-Puffer im internen RAM und startet den Transfer bei Bedarf am nächsten VSync neu. [Waveshare RGB-Demo](https://docs.waveshare.com/ESP32-S3-Touch-LCD-7/Arduino/Arduino-RGB-LCD-Demo) · [Espressif-Boardprofil](https://github.com/esp-arduino-libs/ESP32_Display_Panel/blob/v1.0.4/src/board/supported/waveshare/BOARD_WAVESHARE_ESP32_S3_TOUCH_LCD_7.h)

Die deutschen Zusatzglyphen stammen aus Montserrat Medium, das LVGL 9.3.0 mitliefert. Die drei Fallback-Tabellen wurden mit lv_font_conv 1.5.3 erzeugt und enthalten nur die benötigten Zeichen. [Montserrat-Lizenz](src/fonts/Montserrat-OFL.txt)

Der Waveshare-SpoolmanScale-Fork (Stand `a9f3209`, GPL-3.0) bestätigt RGB565, GT911 und CH422G, verwendet RGB-Bounce-Puffer und PSRAM für LVGL-Zeichenstreifen und skaliert große Teile seiner 480 × 320-Oberfläche. Seine WLAN-Logik unterstützt unter anderem gespeicherte Netze und einen AP-Fallback. Die SpoolmanScale-Dokumentation und die zugehörige GPL-3.0-Firmware beschreiben Sensorbus, WLAN-Einrichtung und unterschiedliche Backend-Zugänge. Veyra übernimmt daraus die Konzepte der PSRAM-Streifen und des getrennten Sensorbusses. UI, LVGL-Anbindung, Einrichtung am Touchdisplay, Wiederverbindung und Geräte-API-Client sind eigenständig entwickelt. Aus den Referenzprojekten wurden keine Quelltexte oder Assets kopiert. [Waveshare-Fork](https://github.com/wolfrage76/Waveshare-Spoolman-Scale/tree/a9f3209) · [SpoolmanScale-Dokumentation](https://niko11111.github.io/SpoolmanScale-Docs/) · [Upstream-Lizenz](https://github.com/Niko11111/SpoolmanScale/blob/main/LICENSE)

## Board und Sensoranschlüsse

| Signal | Befund für ESP32-S3-Touch-LCD-7 |
| --- | --- |
| Display | Paralleles RGB565. PCLK auf GPIO 7, DE auf GPIO 5, VSYNC auf GPIO 3 und HSYNC auf GPIO 46. LCD-Reset und Hintergrundbeleuchtung liegen auf CH422G EXIO3 und EXIO2. |
| Touch und interner I²C-Bus | GT911 und CH422G teilen GPIO 8 (SDA) und GPIO 9 (SCL). Der GT911 nutzt GPIO 4 als Interruptleitung und CH422G EXIO1 für Reset. Der äußere I²C-Stecker hängt am selben Bus. CH422G und PN532 können dort auf die 7-Bit-Adresse `0x24` reagieren. |
| Geplanter Sensorbus | GPIO 43 (TXD) und GPIO 44 (RXD) sind UART0-Signale. Der UART-Umschalter routet sie entweder zum USB-UART-Wandler oder zur UART2-Stiftleiste. Die spätere I²C-Nutzung setzt die Stellung **UART2** und passende Pull-ups voraus. GPIO 43 führt beim Booten potenziell ROM-Ausgaben. |
| Geplanter PN532-Reset | GPIO 6 ist am Sensoranschluss als AD herausgeführt. Für den späteren Reset die Belegung, das 3,3-V-Signal und den konkreten Reset-Eingang des PN532-Moduls am Gerät prüfen. |
| USB und Speicher | Native USB-Daten liegen auf GPIO 19/20, die das Board zwischen USB und CAN umschaltet. Flash und Octal-PSRAM verwenden ihre eigenen Speicherleitungen. Das Firmware-Logging verwendet natives USB Serial/JTAG, damit die Anwendung UART0 freilässt. |

In 4.1 bleiben GPIO 43, 44 und 6 auf Anwendungsseite unkonfiguriert. Für 4.2/4.3 zuerst Platinenrevision, UART-Umschalter, Buspegel, Pull-ups, gemeinsame Masse und Stromversorgung der Module prüfen. Ob die geplanten 3,3 V für die Sensoren geeignet sind, hängt von den eingesetzten Breakouts ab. Das Board selbst benötigt 5 V. [Waveshare-Anschlüsse](https://docs.waveshare.com/ESP32-S3-Touch-LCD-7) · [Waveshare-Schaltplan](https://files.waveshare.net/wiki/ESP32-S3-Touch-LCD-7/ESP32-S3-Touch-LCD-7-Sch.pdf) · [Referenz-Sensorbus](https://github.com/wolfrage76/Waveshare-Spoolman-Scale/blob/a9f3209/src/boards/waveshare_s3_lcd7/board_config.h)

## Kompilieren und flashen

Das Build-Profil setzt die angegebenen 16 MB Flash voraus. Der öffentlich verfügbare V1.2-Schaltplan nennt ein N8R8-Modul mit 8 MB Flash. Prüfe deshalb die tatsächliche Flashgröße deiner Platine vor dem Upload, etwa über die Modulfamilie oder mit `esptool --chip esp32s3 --port <Port> flash-id`. [Waveshare-Schaltplan V1.2](https://files.waveshare.net/wiki/ESP32-S3-Touch-LCD-7/ESP32-S3-Touch-LCD-7-Sch.pdf)

Vorausgesetzt sind Python 3.12 mit pip und Git. `platformio.ini` fixiert pioarduino 54.03.21 mit Arduino-ESP32 3.2.1, ESP32 Display Panel 1.0.4, ESP32 IO Expander 1.1.1 und esp-lib-utils 0.2.0 (jeweils Apache-2.0 für die drei Espressif-Bibliotheken) sowie LVGL 9.3.0 (MIT). Das lokale Boardprofil konfiguriert 16 MB Flash, QIO, Octal-PSRAM, die Arduino-Partitionstabelle `default_16MB.csv` und einen 6,25-MiB-App-Slot.

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r firmware/requirements-build.txt
pio run -d firmware -e waveshare_lcd7
pio run -d firmware -e waveshare_lcd7_demo
~~~

1. Das Board direkt über den nativen USB-Type-C-Anschluss verbinden. Bei Bedarf mit gedrückter BOOT-Taste kurz RESET betätigen und BOOT wieder loslassen. Falls der native Port ausbleibt, kann zum Flashen der USB-UART-Port mit Umschalter auf UART1 verwendet werden.
2. Port mit `pio device list` identifizieren. Unter Linux ist der native Port typischerweise `/dev/ttyACM0`. Flashen verändert die installierte Firmware und die Partitionstabelle. Bestehende Geräte-Einstellungen zuvor sichern, falls sie noch gebraucht werden.
3. Übertragen und neu starten.

~~~bash
pio run -d firmware -e waveshare_lcd7 -t upload --upload-port /dev/ttyACM0
pio device monitor -d firmware --port /dev/ttyACM0 --baud 115200
~~~

Der Demo-Build nutzt dieselbe Anzeige und Touch-Eingabe. **Verbindung simulieren** wechselt zwischen Erfolg, abgelehntem Schlüssel und nicht erreichbarem WLAN. Demo-Eingaben bleiben flüchtig. WLAN und TLS sind im Demo-Build deaktiviert. Für diesen Modus beim Flashen `waveshare_lcd7_demo` auswählen.

## Erstkonfiguration und Loki

1. Einen Geräteschlüssel in der vorgesehenen Veyra-Instanz mit `python -m app.device_keys create 'Filamentwaage'` im API-Container provisionieren. Die [Geräte-API-Dokumentation](../docs/device-api.md) zeigt den vollständigen Compose-Befehl.
2. Am Display **Einstellungen** öffnen. WLAN-Namen, WLAN-Passwort, Basisadresse und Geräteschlüssel eingeben. Die Basisadresse ist die vom WLAN aus erreichbare HTTPS-Adresse des geschützten Veyra-Zugangs auf Loki, z. B. `https://veyra.example.org`. Optional sind ein Port und ein abschließender Schrägstrich. Der Pfad `/api/devices/v1` wird intern ergänzt.
3. **Speichern und testen** betätigen. Der Startbildschirm zeigt die letzte Verbindungsprüfung an. Die Firmware verbindet sich nach einem WLAN-Abbruch selbstständig neu und prüft das Backend bei bestehendem WLAN ungefähr alle 30 Sekunden.

Die Firmware prüft Hostname und TLS-Zertifikat mit dem CA-Bündel des SDK. Vor der ersten Prüfung synchronisiert sie die Uhr über `pool.ntp.org`. Falls Loki eine eigene CA nutzt, lokal `firmware/include/veyra_local_ca.hpp` anlegen und darin `VEYRA_LOCAL_ROOT_CA` als C-String oder Raw-String-Literal mit dem **öffentlichen CA-Zertifikat** im PEM-Format definieren. Diese ignorierte Datei ersetzt das Standardbündel für den Build. Für die spätere Geräteanbindung muss der HTTPS-Zugang die vorhandene Geräte-API weiterleiten. In 4.1 wurde das produktive Loki-Deployment nicht geändert.

Der Test sendet `GET /api/devices/v1/measurements/00000000-0000-0000-0000-000000000000` mit `Authorization: Bearer …`. Die API authentifiziert vor dem Lesen. Das konkrete JSON `{"detail":"Messung nicht gefunden"}` mit HTTP 404 bestätigt den Zugriff. Andere 404-Antworten, etwa die eines Proxys, gelten als Fehler. Die Firmware verfolgt keine Weiterleitungen. Der Test erzeugt keine Messung.

## Grenzen und Inbetriebnahmeprüfung

- WLAN läuft im Stationsmodus auf 2,4 GHz. SSID und Passwort werden manuell eingegeben. Die eingebaute Touch-Tastatur deckt die üblichen ASCII-Zeichen ab. WLAN-Enterprise, IPv6-Literale in der Serveradresse und ein Einrichtungsportal sind außerhalb dieses Meilensteins.
- WLAN-Passwort und Geräteschlüssel werden verdeckt dargestellt und in der Standard-NVS-Partition gespeichert. Der Build aktiviert keine Flash-Verschlüsselung. Vor Abgabe des Geräts kann der Schlüssel serverseitig widerrufen und der Flash bewusst gelöscht werden.
- Displayorientierung, Touch-Treffpunkte, Bildstabilität unter WLAN-Last, Stromversorgung, Wiederverbindung und TLS-Handshake sind auf der Waage zu prüfen. Für 4.1 stand kein reales Gerät zur Verfügung. Am besten zuerst den Demo-Build flashen und danach mit einem Testschlüssel den regulären Build prüfen.

## Verifikation in 4.1

| Prüfung | Ergebnis |
| --- | --- |
| `pio run -d firmware -e waveshare_lcd7 -e waveshare_lcd7_demo` | Beide ESP32-S3-Builds erzeugen ein Flash-Image. |
| `cppcheck --std=c++20 --enable=warning,performance,portability --error-exitcode=1 --suppress=missingInclude --suppress=missingIncludeSystem -I firmware/include firmware/src` | Cppcheck 2.11 meldet keine Befunde im Firmware-Quellbaum. Die SDK-Header prüft der Board-Build. |
| LVGL-Host-Smoke-Test | Startansicht, Einstellungen, maskierte Eingabe und simulierter Statuswechsel im 800 × 480-Framebuffer geprüft. |
| `python -m unittest discover -s tests -v` | SQLite 14 bestanden. Mit `VEYRA_TEST_POSTGRES_DSN` auf einer lokalen PostgreSQL-17-Testdatenbank 13 bestanden und der SQLite-spezifische Wiederherstellungstest übersprungen. Der neue Test sichert die Antworten des Firmware-Verbindungstests ab. |
| `actionlint .github/workflows/firmware.yml`, `node --check static/app.js` und `git diff --check` | Erfolgreich. |
