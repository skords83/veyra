# Interne Administratoranmeldung

Ein lokales Administratorkonto, keine Registrierung und keine externen Dienste.
Die Migration `007_admin_auth` ergänzt ausschließlich drei Tabellen und einen Index.
Katalog, Spulen, NFC-Zuordnungen, Gerätekopplungen/-schlüssel und OTA-Aufträge werden
nicht geändert. Firmware, NVS, WLAN-Konfiguration und Geräteidentität bleiben unberührt.

## Sicherheitsentscheidungen

- Argon2id: 64 MiB, drei Durchläufe, Parallelität 1, zufälliges Salt. Neue Passwörter
  haben 15–1024 Zeichen; keine Standardzugangsdaten. Eingabe nur interaktiv, nicht als CLI-Argument.
- 256-Bit-Zufallssitzungen; nur SHA-256 des Tokens in der Datenbank. Absolute Laufzeit
  zwölf Stunden. Neuanmeldung ersetzt die aktuelle Sitzung; Abmeldung löscht sie.
  Passwortwechsel/-wiederherstellung widerruft sämtliche Sitzungen.
- Cookie `__Host-veyra-session`: Secure, HttpOnly, SameSite=Strict, Path=/, keine Domain.
  CSRF-Token wird sitzungsgebunden abgeleitet und nur im Arbeitsspeicher der Seite gehalten.
  Alle Browseränderungen verlangen Token und exakten `VEYRA_PUBLIC_ORIGIN`.
  Login verlangt Origin, JSON und einen eigenen Requestheader (kein CORS freigeschaltet).
- Fünf Fehlversuche je 15-Minuten-Fenster, installationsweit und transaktionsgesichert
  in der Datenbank. Gilt über Prozesse und Neustarts hinweg; Forwarded-IP und wechselnde
  Benutzernamen umgehen es nicht. Absichtliches Ausschöpfen kann die Anmeldung zeitweise
  blockieren; bestehende Sitzungen funktionieren weiter. Lokaler Passwortreset hebt die Sperre auf.
- Standardmäßig alle Routen geschützt, einschließlich zukünftiger Verwaltungsrouten.
  Öffentliche Ausnahmen: Login/Anmeldung und deren CSS/JS, Healthcheck, Lizenztext,
  Geräteprotokoll `/api/devices/v1/` sowie exakt die beiden Pairing-Geräterouten.
  Deren eigene Bearer-/Einmalberechtigungen bleiben bestehen. `/docs`, `/redoc` und
  `/openapi.json` sind deaktiviert. Geräte-Bearer werden auf Verwaltungsrouten abgewiesen.
- Keine Proxy-Identitätsheader. TLS-/Forwarded-Konfiguration dient nur Transport und
  Pairing-HTTPS-Erkennung. Auth-Antworten und Bestandsdaten werden nicht gecacht.

Cookie-/CSRF-Entscheidungen folgen dem
[OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

## Umstellung nach ausdrücklicher Produktionsfreigabe

Diese Anleitung ist keine Deployment-Freigabe. Der PR verändert Loki nicht.

1. Bestehenden Stacknamen, Compose-Projektnamen und `pgdata`-Volume beibehalten.
   Vorher einen konsistenten PostgreSQL-Dump erstellen und Wiederherstellbarkeit prüfen:
   `docker compose exec -T db pg_dump -U veyra -d veyra -Fc > veyra-before-auth.dump`.
   Backup enthält sensible Bestands-/Schlüsseldaten und muss geschützt aufbewahrt werden.
2. `.env` um `VEYRA_PUBLIC_ORIGIN=https://<eigener-host>` ohne abschließenden Slash
   ergänzen. TLS-Zertifikat muss von Browsern und Geräten akzeptiert werden.
   `VEYRA_TRUSTED_PROXY_IPS` auf die tatsächlichen Proxy-Adressen beschränken, niemals `*`.
   Backend bleibt auf Loopback/internem Netz; kein öffentlicher PostgreSQL-Port.
3. Proxy reicht Host, Origin, Cookie, Set-Cookie und Geräte-Authorization durch.
   Alte Basic-/SSO-Anmeldung und `X-Veyra-Ota-*`-Injektion für Veyra entfernen;
   `VEYRA_OTA_PROXY_TOKEN`/`VEYRA_OTA_ADMIN_ORIGIN` werden nicht mehr verwendet.
   Keine Loginbodies, Cookies oder Authorization-Header protokollieren.
   Bestehende Geräte-URLs und TLS-Vertrauenskette beibehalten.
4. Geprüftes Image auswählen und API mit dem bestehenden Datenvolume starten.
   Die additive Migration läuft beim Start in einer Transaktion. Ohne Konto bleibt
   die Verwaltung geschlossen; vorhandene Geräteschlüssel funktionieren weiterhin.
5. Interaktiv auf dem Server ausführen:

   ```sh
   docker compose exec api python -m app.admin init
   ```

   Benutzername und zweimal das neue Passwort eingeben. Kein Passwort in `.env`,
   Shell-History, Repository oder PR. Zweites `init` wird abgewiesen.
6. HTTPS-Adresse öffnen und anmelden. Bestandszahlen, NFC, Einstellungen und Geräte
   mit dem vorherigen Stand vergleichen. Mit dem vorhandenen Waveshare-Schlüssel
   Verbindung und Messworkflow prüfen; nicht neu koppeln oder flashen.
7. OTA bleibt ohne explizites Override deaktiviert. Falls bereits vorbereitet,
   öffentlichen RSA-3072-Schlüssel Read-only mounten und erst nach separater Freigabe
   `VEYRA_OTA_ENABLED=1` setzen. Upload/Freigabe/Abbruch benötigen die Sitzung;
   Gerätedownloads weiterhin ausschließlich den bisherigen Geräteschlüssel.

Dockhand: dieselben Umgebungsvariablen in der Stack-Konfiguration setzen, unveränderte
Volumes verwenden und `python -m app.admin init` über eine interaktive API-Containerkonsole
starten (oder `docker compose -f compose.dockhand.yaml exec api ...`).

Bei einem Fehler keine Volumes löschen und kein `down -v` verwenden. Ein Rückwechsel auf
die alte Anwendung hebt deren fehlenden Anmeldeschutz nicht auf: vorher Zugriff am Proxy
sperren bzw. den früheren Schutz vollständig wiederherstellen. Die additive Migration
kann liegen bleiben; Backups nur bei tatsächlich beschädigten Daten zurückspielen.

## Passwortwechsel und Wiederherstellung

Mit lokalem Server-/Containerzugriff, auch bei vergessenem Passwort:

```sh
docker compose exec api python -m app.admin reset
```

Benutzername und neues Passwort werden interaktiv abgefragt. Dadurch werden alle
Sitzungen sofort widerrufen und die Loginbegrenzung zurückgesetzt. Es gibt keine
öffentliche Resetroute, keinen Recovery-Standardcode und keinen zweiten Benutzer.
Server-/Datenbankadministratoren sind folglich Teil der Vertrauensgrenze.

## Prüfung

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check static/app.js
node --check static/login.js
```

Mit einer ausschließlich für Tests bestimmten PostgreSQL-Datenbank zusätzlich:
`VEYRA_TEST_POSTGRES_DSN=postgresql://… python -m unittest discover -s tests -v`.
Die Tests erzeugen isolierte Schemas und entfernen sie wieder. CI verwendet PostgreSQL 17,
eine temporäre HTTPS-Teststrecke und zufällig erzeugte Administratorzugangsdaten.
`tests/auth_browser_smoke.py` prüft Login/Logout und Layout bei 390, 800 und 1440 Pixeln;
die vorhandenen Bestands-, Geräte-, Pairing- und OTA-Browsertests melden sich nun an.

### Tatsächlich ausgeführt am 07.12.2026

- `python -m unittest discover -s tests -v`: 38 Tests mit SQLite erfolgreich.
- `node --check static/app.js`, `node --check static/login.js`, `git diff --check`: erfolgreich.
- `python tests/auth_browser_smoke.py`, `python tests/browser_smoke.py`,
  `python tests/device_browser_smoke.py`: erfolgreich mit lokalem Chromium und einer
  isolierten HTTPS-/SQLite-Instanz; Login, Bestandsbedienung und Geräteeinstellungen
  auf 390/800/1440 Pixeln. Login-Screenshots visuell geprüft.
- `python tests/pairing_browser_smoke.py`: erfolgreich mit eigener temporärer
  HTTPS-Instanz, einschließlich Zertifikatsablehnung, Kopplung, Geräteschlüssel und Replay-Schutz.
- `python tests/firmware_browser_smoke.py`: erfolgreich mit echter FastAPI-/SQLite-API
  über Browser-Routing bei 390/800/1440 Pixeln: signierter Upload, Freigabe, Fortschritt,
  Abschluss sowie deaktivierter Zustand. Keine simulierten Proxy-Identitätsheader mehr.
- `python tests/device_smoke.py`: erfolgreich über lokales HTTPS mit individuellem
  Geräteschlüssel: NFC-Zuordnung, Suche, Berechnung, Verwerfen und Bestätigen.

Die lokalen Browserprüfungen verwenden ausschließlich temporäre Testdaten und Schlüssel.
Docker/PostgreSQL 17 werden zusätzlich im PR-Workflow geprüft; lokal sind keine
Docker-/PostgreSQL-Binaries verfügbar. Reales Waveshare, Loki-Proxy und physischer
OTA-Vorgang wurden nicht verändert oder getestet. Die automatisierten Protokolltests
ersetzen diese spätere Hardwareabnahme nicht.
