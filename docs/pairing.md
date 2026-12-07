# WLAN-Einrichtung und Kopplung (4.2)

Implementiert für Waveshare ESP32-S3-Touch-LCD-7 mit LVGL 9.3.0. PR #10
(Geräteverwaltung) ist gemergt; Migration 005 baut additiv auf 004 auf.
Keine Bereitstellung auf Loki und kein Flashen gehören zu dieser Änderung.

## Vertrauensgrenze und Freischaltung

Veyra hat weiterhin **keine Benutzerkonten**. Die Kopplung ersetzt keinen
Administrationsschutz. Browserzugriff auf die gesamte Oberfläche einschließlich
`/settings/devices` und `/settings/pairing/approve` muss am Reverse Proxy durch
bestehende Administratorauthentifizierung bzw. das ausschließlich vertrauenswürdige
Administrationsnetz geschützt bleiben. Ein Geräteschlüssel gewährt dort keinen Zugriff.
Origin-/Fetch-Metadata-Prüfungen sind zusätzlicher CSRF-Schutz, keine Anmeldung.

Die Kopplung ist standardmäßig deaktiviert. Erst nach Prüfung dieser Trennung in der
gewünschten Installation `VEYRA_PAIRING_ENABLED=1` setzen und den API-Dienst bewusst
neu starten. Beide Compose-Dateien reichen diese Variable durch. Diese Dokumentation
ist keine Freigabe zur Änderung des produktiven Loki-Deployments.

Der HTTPS-Proxy darf für Geräte ausschließlich die bestehende `/api/devices/v1/`
und die beiden neuen **POST**-Routen `/api/pairing/v1/requests` und
`/api/pairing/v1/claim` zugänglich machen. Niemals den gesamten Browserzugang für
unangemeldete Geräte freigeben. Die Backend-Verbindung bleibt intern; nur der echte
Proxy darf Forwarded-Header setzen. Uvicorns `--forwarded-allow-ips` auf die konkrete
Proxy-IP beschränken (nicht `*`). Die API verlangt für beide Kopplungsrouten ein
HTTPS-Schema. Vom Client vorgetäuschte Forwarded-Header dürfen nicht als vertrauenswürdig
gelten. Bestehende Geräte-API-Authentifizierung bleibt unverändert.

Am Proxy kleine Request-Limits (z. B. 4 KiB für diese beiden Routen), angemessene
Verbindungs-/Anfrageraten und keine Protokollierung von Authorization-Headern oder
Antwortkörpern konfigurieren. Die Anwendung begrenzt zusätzlich die Erstellung
transaktionssicher auf 12 Anfragen pro Minute und 32 Einträge pro fünf Minuten,
prozessübergreifend in der Datenbank. Das begrenzt Speicher und Anfragen, garantiert
aber keine Verfügbarkeit gegenüber absichtlicher Ausschöpfung des Limits.

## Erstinbetriebnahme

1. Ohne gespeichertes WLAN startet die Waage einen temporären WPA2-Zugang mit Namen
   `Veyra-…`. Das Display zeigt das pro Start neu erzeugte Passwort (24 zufällige
   Hex-Zeichen / 96 Bit). Es gibt kein Standardpasswort. Ein Client ist zugelassen.
2. Mit diesem Netz verbinden und **http://192.168.4.1** öffnen. Ein automatisches
   Captive-Portal-/DNS-Popup wird nicht vorausgesetzt. WLAN-SSID, WLAN-Passwort und
   die erreichbare **HTTPS-Basisadresse von Veyra** eingeben. Die Adresse wird bewusst
   angegeben; das Gerät errät keine Instanz. Das Formular enthält ein zufälliges,
   nur im lokalen Portal verfügbares CSRF-Geheimnis.
3. Die Waage prüft die WLAN-Verbindung. Erst bei erfolgreichem WLAN-Beitritt werden
   diese Daten als gemeinsamer NVS-Datensatz gespeichert. Der Einrichtungszugang
   endet dann; unabhängig davon endet er spätestens nach zehn Minuten. Bei falschem
   Passwort innerhalb dieser Zeit die Seite neu öffnen und korrigieren. Danach am
   Display **Einstellungen → Kopplung → WLAN einrichten** erneut starten.
4. Display zeigt lokale IP und WLAN-/TLS-/Serverstatus. Für TLS benötigt die Waage
   eine plausible Uhrzeit (NTP über `pool.ntp.org`). Hostname und CA werden geprüft;
   Weiterleitungen werden nicht verfolgt. Eine private CA kann wie bisher über
   `veyra_local_ca.hpp` eingebunden werden. Niemals die Zertifikatsprüfung deaktivieren.
5. Nach WLAN-Beitritt ohne gespeicherten Geräteschlüssel startet die Kopplung. QR-Code
   scannen oder **Einstellungen → Geräte → Mit Code koppeln** in Veyra öffnen.
   Den achtstelligen Code mit dem Display vergleichen, Gerätenamen eingeben und
   **Gerät verbindlich koppeln** bestätigen. Nur selbst gestartete Anfragen bestätigen.
6. Die Waage holt den Schlüssel ab, speichert ihn und führt den authentifizierten,
   lesenden Geräte-API-Test aus. Erst dessen Erfolg zeigt **Mit Veyra verbunden**.
   In Veyra anschließend **Geräte laden** wählen. Registrierung ist keine Live-Anzeige.

Die manuelle Eingabe aller vier Felder einschließlich Geräteschlüssel bleibt unter
**Einstellungen → Speichern und testen** verfügbar. Ohne Schlüssel können WLAN und
Server dort eingegeben und anschließend unter **Kopplung → Neu koppeln** verwendet
werden. SSID und Passwort unterstützen 2,4-GHz-Personal-Netze, kein Enterprise-WLAN.
Das Portal läuft nur im temporären, passwortgeschützten AP; WLAN-Zugangsdaten werden
nicht an Veyra übertragen.

## Erneute Kopplung und Wiederherstellung

**Einstellungen → Kopplung → Neu koppeln** erzeugt eine neue Anfrage. Die bisherige
NVS-Konfiguration bleibt bei diesem Weg erhalten, bis der neue Schlüssel gespeichert
wurde. Bei erfolgreicher Kopplung entsteht bewusst ein **neuer Geräteeintrag**: Eine
nicht authentifizierte Anfrage darf keine beliebige bestehende Identität übernehmen.
Den alten Eintrag anschließend in Veyra ausdrücklich widerrufen. Netzwerkneueinrichtung
über das Portal speichert hingegen nach erfolgreichem WLAN-Test die neue Verbindung
zunächst ohne Schlüssel; danach erfolgt die neue Kopplung.

Anfrage und Abholgeheimnis leben nur fünf Minuten. Neustart vor Schlüsselabholung,
verlorene Antwort nach einmaliger Ausgabe oder fehlgeschlagene NVS-Speicherung können
nicht durch erneutes Abholen repariert werden. **Neu koppeln** starten und eventuell
bereits registrierte, unbenutzte Einträge in Veyra widerrufen. Automatische unbegrenzte
Neuanfragen werden vermieden. Bei Netzverlust kann die bestehende Anfrage innerhalb
ihrer Frist weiter abgefragt werden. Ein widerrufener Schlüssel führt zu einem
Authentifizierungsfehler und erfordert eine bewusste Neukopplung.

## Protokoll und Sicherheit

- `POST /api/pairing/v1/requests`: liefert Code, 256-Bit-Abholgeheimnis `token`,
  `expires_in: 300` und `interval: 5` über geprüftes TLS. Die Datenbank speichert nur
  dessen SHA-256-Hash; QR/Code enthalten weder Token noch API-Schlüssel.
- QR-Inhalt: `<konfigurierte HTTPS-Instanz>/#einstellungen/geraete/koppeln/<Code>`.
  Der Fragmentteil wird nicht als HTTP-URL zum Server übertragen. Die Weboberfläche
  entfernt ihn beim Öffnen aus dem aktuellen History-Eintrag. Der Code ist sichtbar
  und stellt **keine Berechtigung** zum Abholen eines Schlüssels dar.
- `POST /settings/pairing/approve`: geschützter Browserzugang, JSON `{code, name}`.
  Bestätigung nur einmal und innerhalb der Frist; keine Ausgabe des Schlüssels.
- `POST /api/pairing/v1/claim`: das zufällige Token als Bearer-Header bindet die
  Abholung kryptografisch an den anfragenden Client. Nur TLS schützt den Transport
  dieses Besitznachweises. Vor Bestätigung HTTP 202; danach einmal HTTP 200 mit
  individuellem API-Schlüssel. Schlüsselgenerierung, Speicherung seines Hashs und
  Verbrauch der Anfrage sind eine serialisierte Transaktion (SQLite/PostgreSQL).
  Wiederholung oder Ablauf: HTTP 410; unbekanntes Token: HTTP 401. Ein Code allein
  reicht nicht. Keine Schlüssel in URL, QR-Code, Browser oder normalen Serverlogs.
- API-Schlüssel werden erst bei Abholung generiert; kein dauerhafter Klartextschlüssel
  liegt in der Datenbank. Erfolgreiche Antworten tragen `Cache-Control: no-store`.
- Alte Einträge werden beim nächsten Start einer Anfrage entfernt. Die Obergrenze
  begrenzt die Tabelle auch ohne Hintergrundjob. Es entsteht keine Geräteidentität
  allein durch Start oder Bestätigung.
- NVS bleibt wie bisher unverschlüsselt; physischer Flash-Zugriff kann Zugangsdaten
  offenlegen. Flash-Verschlüsselung/Secure Boot sind nicht Teil dieses Meilensteins.

## Ressourcen und Grenzen der Tests

Das Portal verarbeitet nur einen Client, höchstens 3072 Bytes Gesamteingabe und
1024 Bytes Formularinhalt mit einer Sekunde Lesefrist. Doppelte Längenangaben,
Transfer-Encoding, unvollständige Prozentkodierung, NUL-Zeichen und zu lange Felder
werden verworfen. TLS-Antworten sind auf 767 Bytes begrenzt. Netzwerk und LVGL laufen
getrennt; Status und öffentliche Einrichtungsdaten werden unter einer kurzen
Critical Section kopiert. Kein Netzwerktask greift auf LVGL zu.

Die Netzwerktask hat 12 KiB Stack. Der LVGL-Pool bleibt 96 KiB im PSRAM. Der QR-Code
nutzt LVGLs I1-Bitmap; die horizontale Korrektur (0,92939) arbeitet zeilenweise mit
32 Bytes Hilfspuffer direkt auf dem Bitmap. Dadurch entsteht keine große RGB-
Transformationsfläche. Fonts, native 800×480-Geometrie und Touchkoordinaten bleiben
unverändert. Die Demo zeigt simulierten AP und QR-Code ohne Netzwerk/NVS-Schreibzugriff.

Verifikation und gemessene Buildwerte siehe [Verifikation 4.2](verification-4.2.md).
**Erst auf echter Hardware prüfbar:**

- WPA2-Verbindung mit Telefon/Notebook, Kanalwechsel AP/STA, zehnminütiges Abschalten,
  falsches WLAN-Passwort und erneute Eingabe; Erreichbarkeit von 192.168.4.1.
- Bildstabilität und Touch während WLAN/TLS, physische QR-Lesbarkeit und Geometrie.
- Tatsächlicher interner Heap/PSRAM-Minimalwert und Task-Stack-High-Water-Mark bei
  Portalzugriff, TLS-Handshake und wiederholter Kopplung. Statische Buildwerte und
  Host-LVGL-Pool messen diese dynamischen ESP32-Allokationen **nicht**.
- NVS-Persistenz über Kaltstart sowie Verhalten bei Stromverlust/vollem NVS während
  eines Schreibvorgangs; bestehender Datensatz wird in einem `putBytes` geschrieben.
- NTP-Blockade, falsche/abgelaufene/private CA, Hostnamenfehler, nicht erreichbarer
  Server, Widerruf, verlorene Schlüsselantwort und erneute Kopplung an echtem Loki.

Keiner dieser Hardwarepunkte ist durch die automatisierten Tests als bestanden belegt.

Referenzen: [LVGL 9.3 QR-Code](https://lvgl.io/docs/open/9.3/details/libs/qrcode.html),
[ESP-IDF HTTP/TLS-Diagnose](https://docs.espressif.com/projects/esp-idf/en/v5.4.3/esp32/api-reference/protocols/esp_http_client.html).
