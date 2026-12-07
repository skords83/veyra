# Firmware-OTA: Umsetzung und Abnahme (Entwurf)

## Ausgangslage

- Waveshare ESP32-S3-Touch-LCD-7: nachgewiesen 16 MiB Flash und 8 MiB PSRAM.
- Produktivfirmware: PlatformIO `waveshare_lcd7`, Arduino-ESP32 3.2.1, ESP-IDF 5.4.0.
- Aktuelles Boardprofil verwendet `default_16MB.csv` mit einem großen App-Slot; eine sichere OTA-Partitionierung ist noch nicht vorhanden.
- Gerät ist bereits über HTTPS und einen individuellen Bearer-Schlüssel an Veyra gekoppelt.
- Veyra-Webverwaltung besitzt keine eigene Anmeldung; die Verwaltungsoberfläche muss vor einer OTA-Freigabe durch den Reverse Proxy geschützt werden.

## Zielablauf

1. Administrator lädt eine geprüfte Firmware in der geschützten Veyra-Webverwaltung hoch und gibt sie für genau ein registriertes Gerät frei.
2. Gerät fragt den OTA-Auftrag mit bestehendem Geräteschlüssel ab; kein öffentlicher Update-Befehl und keine ungeschützte Update-URL.
3. Gerät lädt die Binärdatei über verifiziertes HTTPS, prüft erwartete Größe, SHA-256 und kryptografische Signatur, schreibt ausschließlich in den inaktiven OTA-Slot.
4. Erst nach vollständiger Prüfung erfolgt der Boot-Slot-Wechsel. Gerät startet neu und meldet Version sowie Installationsstatus.
5. Neue Firmware bestätigt den Boot erst nach grundlegender Selbstprüfung (Display, Netzwerk-Task, NVS-Zugriff); bei fehlgeschlagenem Start greift der Bootloader-Rollback.
6. WLAN-Daten, Serveradresse und Geräteschlüssel bleiben bei Updates erhalten.

## Partitionierung und Migration

- 16-MiB-Partitionstabelle mit `nvs`, `otadata`, `phy_init` (falls benötigt), zwei ausreichend großen `ota_0`/`ota_1`-App-Slots und optionaler Datenpartition entwerfen.
- Tatsächliche Binärgröße und Flash-Offsets vor dem Festlegen prüfen; Partitionstabelle und Firmware müssen zusammenpassen.
- **Einmaliger USB-Flash für die OTA-fähige Basisversion** einschließlich Partitionstabelle; nicht versuchen, die bisherige Ein-Slot-Aufteilung aus der laufenden Firmware heraus zu migrieren.
- Vor der Migration NVS-Daten sichern oder die erneute WLAN-/Gerätekopplung als Wiederherstellungsweg dokumentieren. Eine neue Partitionstabelle darf NVS nicht versehentlich überschreiben.

## Sicherheit

- Die administrative Update-Freigabe bleibt ausschließlich am geschützten Browserzugang; niemals über die öffentlich erreichbare Geräte-API.
- Geräte-API authentifiziert alle OTA-Abfragen und Statusmeldungen und bindet Aufträge an die registrierte Geräte-ID.
- Signaturprüfung auf dem ESP32 mit fest eingebettetem öffentlichem Schlüssel; Hashprüfung allein genügt nicht gegen einen kompromittierten Update-Server.
- HTTPS-Zertifikatsprüfung nicht deaktivieren. Keine Geräte- oder Admin-Schlüssel in URL, Logs oder Firmwarepaketen.
- Versionen, Hardwareziel, Imagegröße und Ablaufzeit prüfen; Downgrade standardmäßig verweigern.
- Update darf nicht die erfolgreiche Kopplung oder NVS-Einstellungen löschen.
- Veyra-Rootroute `/` derzeit potenziell öffentlich: **vor Bereitstellung absichern**. `--forwarded-allow-ips` auf tatsächliche vertrauenswürdige Proxy-Verbindungen begrenzen.

## Implementierungsschritte

1. Firmware-Partitionstabelle und OTA-Boot/Rollback als getrennte, testbare Änderung.
2. Geräte-API für authentifizierte Update-Abfrage und Statusmeldungen; Admin-API für Upload und Freigabe mit Audit-Status.
3. Firmware-Download, Verifikation, Installation und Statusanzeige am Gerät.
4. Weboberfläche `Einstellungen → Geräte`: aktuelle/verfügbare Version, Update starten, Fortschritt, Fehler und Verlauf.
5. Host-/API-Tests und echter Hardwaretest: erfolgreicher Updatepfad, Netzwerkabbruch, beschädigtes Image, falsche Signatur, Stromausfall, fehlgeschlagener Boot, NVS-Erhalt.

## Abnahme

- Erstes Update von der USB-installierten OTA-Basis per Weboberfläche ohne USB.
- Gerät zeigt nach Neustart neue Version und `Mit Veyra verbunden`.
- Fehlgeschlagene Downloads oder Verifikationen verändern die aktive Firmware nicht.
- Fehlgeschlagener Boot rollt zurück; bestehende WLAN-/Kopplungsdaten bleiben erhalten.
- Keine Firmwarefreigabe über anonym erreichbare Verwaltungsendpunkte.

**Status:** Architektur- und Sicherheitsanforderungen festgehalten. Noch keine OTA-Firmware oder Server-API implementiert; keine Produktionsänderungen.
