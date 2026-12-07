# Firmware-OTA: Implementierung und Abnahme

Stand: 07.12.2026. Implementiert auf `feature/firmware-ota`; **nicht auf Loki bereitgestellt, nicht auf dem Waveshare installiert und noch nicht auf Hardware abgenommen**. Produktionsfreigabe bleibt standardmäßig gesperrt.

## Ablauf und Grenzen

1. Offline eine Anwendung mit dem eigenen RSA-3072-Schlüssel signieren. Der private Schlüssel bleibt auf dem Signierrechner; Server und Firmware erhalten ausschließlich den öffentlichen Schlüssel.
2. Unter **Einstellungen → Geräte → Firmware** ein `.veyra`-Paket hochladen. Der Server prüft Signatur, Ablaufzeit, Hardwareziel, Versionskennung, Größe, SHA-256 und ESP32-S3-Imageaufbau samt Image-Digest. Der Upload allein erteilt keine Updatefreigabe.
3. Eine neuere Version für genau eine registrierte Waage freigeben. Voraussetzung: Die OTA-Basis mit Prüfschlüssel hat ihre Version bereits authentifiziert gemeldet. Pro Gerät ist höchstens ein Auftrag aktiv. Aufträge gelten höchstens eine Stunde und niemals länger als das signierte Paket.
4. Die Waage fragt alle ungefähr 30 Sekunden nach erfolgreicher HTTPS-Verbindungsprüfung nach Aufträgen. Download und Status verwenden ausschließlich ihren bestehenden Bearer-Geräteschlüssel, keine Zugangsdaten in URLs. Keine Weiterleitungen, kein TLS-Fallback; Zertifikatsprüfung mit Espressif-CA-Bundle bzw. bestehender expliziter lokaler Root-CA.
5. Vor dem Schreiben: Signatur, Hardware, strikt höhere Versionsnummer, Frist und Slotgröße prüfen. In den inaktiven Slot streamen, Fortschritt melden, exakte Content-Length, vollständige Übertragung und SHA-256 prüfen. `esp_ota_end()` validiert zusätzlich das ESP-Image. Erst dann Bootziel wechseln und neu starten.
6. Bootbestätigung erst nach initialisiertem Display/Touch/PSRAM, mindestens fünf Sekunden laufendem UI-Loop, lebendem Netzwerk-Task und lesbarer/gültiger NVS-Konfiguration. Der Internetzugang ist kein Bootkriterium. 60-Sekunden-Timer bei ausstehender Bestätigung; fehlgeschlagene Selbstprüfung führt zum Rollback. Neustarts vor Bestätigung werden vom Rollback-Bootloader behandelt.
7. Ein eigener kleiner NVS-Datensatz hält Auftrag und Zielversion über den Neustart fest. Die neue Firmware meldet Erfolg; die alte meldet nach Rollback einen Bootfehler. Meldungen werden nach Verbindungsfehlern wiederholt. Abgelaufene Aufträge bleiben als „abgelaufen“ sichtbar, auch wenn ein sehr spätes Gerät inzwischen die Zielversion meldet.

Unterbrochene Downloads werden verworfen, nicht fortgesetzt. Nach Neustart während eines Downloads wird der Auftrag als unterbrochen beendet. Ein neuer Versuch benötigt eine neue administrative Freigabe. Wartende Aufträge sind abbrechbar; laufende Installationen nicht. Erfolgsmeldungen am Display verschwinden nach 15 Sekunden zugunsten des normalen Verbindungsstatus. Fehler bleiben sichtbar. Pixelgeometrie, Displaytreiber und Fontdateien werden nicht geändert.

## Administrative Sicherheitsgrenze — vor Betrieb zwingend

Alle Verwaltungsrouten verwenden die interne [Administratoranmeldung](authentication.md).
Firmware-Upload, Freigabe und Abbruch erfordern eine gültige Sitzung, den konfigurierten
HTTPS-Origin und den sitzungsgebundenen CSRF-Token. Die protokollierte Identität stammt
vom Administratorkonto. `X-Veyra-Ota-Admin` und `X-Veyra-Ota-User` gewähren keinen Zugriff;
die bisherigen Variablen `VEYRA_OTA_PROXY_TOKEN` und `VEYRA_OTA_ADMIN_ORIGIN` entfallen.

OTA bleibt standardmäßig deaktiviert. Zum bewussten Aktivieren sind `VEYRA_OTA_ENABLED=1`
und ein lesbarer RSA-3072-Schlüssel unter `VEYRA_OTA_PUBLIC_KEY_FILE` erforderlich.
`compose.ota.example.yaml` ist weiterhin ein explizites Override mit einem Read-only-Mount
für ausschließlich den öffentlichen Schlüssel. Signaturprüfung und gerätebezogene
Freigaben bleiben unverändert. Download und Statusmeldungen benötigen weiterhin den
individuellen Geräteschlüssel, keine Administratorsitzung.

Der TLS-Proxy muss Cookies, Origin und Geräte-Authorization weiterreichen. Kein Proxy-Login
oder Identitätsheader ist erforderlich. Backend-Port intern halten, Forwarded-IPs auf den
echten Proxy begrenzen und Uploadlimits für Pakete bis 9 MiB passend einstellen.
Die Loki-Topologie und deren Absicherung sind hier nicht überprüft oder verändert worden.

## Partitionierung und tatsächlicher Befund

Die Spezifikation nahm einen einzigen App-Slot in `default_16MB.csv` an. Die lokal installierte Arduino-ESP32-3.2.1-Datei enthält tatsächlich bereits zwei Slots à `0x640000`. Das ist kein Nachweis der auf dem Gerät vorhandenen Partitionstabelle; diese muss vor Migration ausgelesen werden.

Die neue explizite `firmware/partitions_ota.csv` nutzt den nicht benötigten Dateisystemplatz:

| Partition | Offset | Größe |
| --- | --- | --- |
| NVS | `0x9000` | `0x5000` (20 KiB, unverändert) |
| OTA-Metadaten | `0xe000` | `0x2000` |
| ota_0 | `0x10000` | `0x7f0000` (8.323.072 Byte) |
| ota_1 | `0x800000` | `0x7f0000` (8.323.072 Byte) |
| Coredump | `0xff0000` | `0x10000` |

Gesamt: genau 16 MiB. Keine Dateisystempartition; Veyra nutzt keine. Keine separate PHY-Partition nötig für dieses Frameworkprofil. Die vorhandene lokale Firmwaredatei war 1.758.512 Byte groß; der aktivierte OTA-Testbuild lag bei ca. 1,78 MB. Beide passen mit erheblicher Reserve. Die Buildprüfung verwendet die tatsächliche Slotgröße.

`veyra/connection-v1` bleibt bytegleich in derselben NVS-Partition; OTA nutzt separat `veyra-ota/pending`. Kein Update löscht WLAN, Serveradresse oder Kopplung. Der Arduino-Hook `verifyRollbackLater()` verhindert dessen vorzeitige automatische Bootbestätigung. Er prüft NVS außerdem vor Arduinos automatischem Erase-on-error-Pfad; bei beschädigtem NVS folgt ein Neustart/Rollback statt stiller Löschung. Ein auch auf der alten Version beschädigtes NVS braucht manuelle Wiederherstellung.

Frameworkbefund: `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=1` im installierten ESP32-S3-qio_opi-SDK. Der Build verweigert Frameworks ohne dieses Flag. Die einmalige USB-Installation muss den zugehörigen Bootloader mitbringen. Grundlage: [ESP-IDF 5.4 OTA und Rollback](https://docs.espressif.com/projects/esp-idf/en/v5.4/esp32s3/api-reference/system/ota.html).

## Erste USB-Installation — erst nach gemeinsamer Prüfung ausführen

**Alle folgenden Befehle sind Anleitung, nicht ausgeführte Geräteaktionen.** Nicht den temporären Testschlüssel oder Testbuild verwenden.

1. Einen langfristigen RSA-3072-Schlüssel offline erstellen und sicher sichern. Beispiel auf dem Signierrechner außerhalb des Repositorys:

   ```bash
   umask 077
   openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out ota-private.pem
   openssl pkey -in ota-private.pem -pubout -out ota-public.pem
   ```

   Der Beispielschlüssel ist dateibasiert und unverschlüsselt; Zugriff auf den Signierrechner und die Sicherung entsprechend schützen. Das aktuelle Paketwerkzeug erwartet einen solchen PEM-Schlüssel. Den privaten Schlüssel niemals auf Loki kopieren oder committen. Ein kompromittierter Signierschlüssel erfordert eine geplante Schlüsselmigration; es gibt keinen eingebauten Fernwechsel auf einen beliebigen neuen Schlüssel.

2. Öffentlichen Schlüssel in die lokal ignorierte Firmwaredatei schreiben und Basisversion bauen:

   ```bash
   python firmware/scripts/package_ota.py header \
     --public-key /sicherer/pfad/ota-public.pem \
     --output firmware/include/veyra_ota_public_key.hpp
   pio run -d firmware -e waveshare_lcd7
   ```

   `firmware/include/veyra_ota_config.hpp` beginnt bei Versionsnummer **1**. Ohne Prüfschlüssel ist OTA absichtlich deaktiviert. Der Demo-Build ist keine OTA-Basis. Vor Upload `firmware.bin`-Größe und generierte `partitions.bin` kontrollieren.

3. USB-Port mit `pio device list` bestimmen. Gerät in den Bootloader versetzen, falls nötig BOOT halten und RESET kurz drücken. Flashgröße prüfen; vollständigen Flash und insbesondere NVS sowie Partitionstabelle sichern. Beispiel mit dem von PlatformIO installierten esptool (Pfad ggf. anpassen):

   ```bash
   export VEYRA_SERIAL_PORT=/dev/ttyACM0
   python ~/.platformio/packages/tool-esptoolpy/esptool.py --chip esp32s3 --port "$VEYRA_SERIAL_PORT" flash-id
   python ~/.platformio/packages/tool-esptoolpy/esptool.py --chip esp32s3 --port "$VEYRA_SERIAL_PORT" read-flash 0x0 0x1000000 /sicherer/pfad/veyra-before-ota.bin
   python ~/.platformio/packages/tool-esptoolpy/esptool.py --chip esp32s3 --port "$VEYRA_SERIAL_PORT" read-flash 0x8000 0x1000 /sicherer/pfad/veyra-partitions-before.bin
   python ~/.platformio/packages/tool-esptoolpy/esptool.py --chip esp32s3 --port "$VEYRA_SERIAL_PORT" read-flash 0x9000 0x5000 /sicherer/pfad/veyra-nvs-before.bin
   ```

   Sicherungen enthalten WLAN- und Geräteschlüssel: privat aufbewahren. Alte Partitionstabelle mit Frameworks `gen_esp32part.py` dekodieren. NVS-Offset und Größe müssen bestätigt sein; bei Abweichung **nicht** nach diesem Schema flashen. Bestehende Dateisystemdaten würden durch die größere App-Aufteilung verloren gehen und sind vorher separat zu bewerten.

4. Einmalig per USB die **vollständige PlatformIO-Basis** übertragen:

   ```bash
   pio run -d firmware -e waveshare_lcd7 -t upload --upload-port "$VEYRA_SERIAL_PORT"
   ```

   Kein `erase-flash`, kein beliebiges „merged.bin“ auf `0x0`, keine Partitionstabellenmigration über OTA. PlatformIO schreibt Bootloader, Partitionstabelle, initiale OTA-Metadaten und App. Die separate NVS-Region darf nicht überschrieben werden. Upload-Offsets vor Bestätigung prüfen. Nach dem Flash NVS-Auslesung mit Sicherung vergleichen, solange noch keine erwarteten NVS-Schreibvorgänge stattgefunden haben; danach WLAN/Server/Kopplung funktional prüfen. Falls Wiederherstellung nötig: gesichertes NVS nur zur passenden Partitionierung wiederherstellen oder WLAN und Kopplung über den vorhandenen Einrichtungsweg neu durchführen. Vollflash-Backup nur als vollständige Rückkehr zum alten Layout verwenden.

5. Displaygeometrie, Touch, WLAN und `Mit Veyra verbunden` prüfen. Öffentlichen Schlüssel auf dem später freizugebenden Backend read-only einbinden, Sitzungs- und CSRF-Schutz testen und erst dann OTA-Verwaltung aktivieren. Basisversion 1 muss in der Geräteübersicht erscheinen.

6. Für das erste OTA Version in `veyra_ota_config.hpp` auf **2** erhöhen, mit demselben öffentlichen Schlüssel bauen, offline signieren:

   ```bash
   pio run -d firmware -e waveshare_lcd7
   python firmware/scripts/package_ota.py pack \
     --private-key /sicherer/pfad/ota-private.pem \
     --image firmware/.pio/build/waveshare_lcd7/firmware.bin \
     --output /sicherer/pfad/veyra-2.veyra --valid-days 30
   ```

   Nur die Anwendungsdatei signieren. Das Werkzeug liest Hardware und Version aus der eingebetteten Buildkennung, prüft das Image und verlangt den zum privaten Schlüssel passenden eingebetteten öffentlichen Schlüssel. Jede neue Veröffentlichung bekommt eine neue, strikt steigende Ganzzahlversion (bis 2.147.483.647). Paket hochladen, für die Waage freigeben, Neustart und Version 2 prüfen. Erst dieses reale Update ist die OTA-Abnahme.

## Protokoll und Speicherung

Paketformat: vier Byte unsigned Big-endian Headerlänge (maximal 2048), JSON `{manifest, signature}`, danach unverändertes Anwendungsimage. Signierte ASCII-Nachricht exakt:

```text
veyra-ota-v1\n<hardware>\n<version>\n<size_bytes>\n<sha256_lower_hex>\n<expires_unix_seconds>\n
```

Signatur: RSA-3072 / PKCS#1 v1.5 / SHA-256, 384 Byte als 768 kleine Hexzeichen. Alle Metadaten einschließlich Ziel und Ablaufzeit sind signiert. Hash allein reicht nicht. Keine automatische Schlüsselerzeugung oder mitgelieferten produktiven Schlüssel.

Migration `006_firmware_ota.sql`: unveränderliche Releases mit Binärdatei (`BYTEA`, SQLite-kompatibel), Gerätestand und Aufträge mit Status/Fehler/Fortschritt und Freigabeidentität. Binärdaten gehören zum Datenbankbackup. Maximale Paketgröße: Slotgröße + 4096 Byte; der Upload wird vor JSON-/Imageprüfung begrenzt. Kein frei wählbarer Dateipfad, keine externe Download-URL, keine Überschreibung vorhandener Versionsnummern. Schreiboperationen nutzen die vorhandene transaktionsübergreifende Writer-Sperre; zusätzlich verhindert ein partieller Unique-Index konkurrierende aktive Aufträge.

| Route | Berechtigung und Funktion |
| --- | --- |
| `GET /settings/firmware` | Administratorsitzung: Releases, Gerätestände, letzte 200 Aufträge |
| `POST /settings/firmware/releases` | Administratorsitzung + Origin + CSRF: binäres signiertes Paket |
| `POST /settings/firmware/devices/{device_id}/jobs` | Administratorsitzung + Origin + CSRF: `{release_id}` |
| `POST /settings/firmware/jobs/{job_id}/cancel` | Administratorsitzung + Origin + CSRF: wartenden Auftrag beenden |
| `POST /api/devices/v1/firmware/poll` | Geräteschlüssel: `{version, hardware}`; nur eigener Auftrag |
| `GET /api/devices/v1/firmware/jobs/{job_id}/image` | Geräteschlüssel: nur eigener aktiver Download |
| `POST /api/devices/v1/firmware/jobs/{job_id}/status` | Geräteschlüssel: validierter Zustandsübergang |

Keine Downgrade-Freigabe. Boot-Rollback ist die eng begrenzte Ausnahme zur Wiederherstellung nach fehlgeschlagenem Start. Keine eFuse-Änderungen, kein Secure-Boot-/Flash-Encryption-Provisioning. Die Anwendungssignatur schützt den OTA-Pfad, nicht gegen physische Flashmanipulation oder bereits beliebig kompromittierte Gerätefirmware. Ein gefälschter Geräte-Status kann mit einem entwendeten Geräteschlüssel gemeldet werden; er autorisiert keine neue Firmwarefreigabe.

## Verifikation und offene Abnahme

Siehe [Prüfprotokoll](verification-ota.md). Hardwaretests stehen ausdrücklich aus: reales Update, WLAN-Abbruch während Schreiben, Stromverlust in jeder Phase, fehlgeschlagener Boot und Rollback, Touch/Panel unter TLS-/Flashlast, NVS-Erhalt, tatsächliche Bootloader-Konfiguration und freier Heap. Ohne diese Tests ist der Stand **reviewfähig, aber nicht produktionsabgenommen**. Lokale Tests prüfen weder Loki noch dessen Proxy.
