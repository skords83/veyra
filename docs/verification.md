# Testprotokoll

## Ausgeführt

- `PYTHONPATH=/tmp/veyra-site VEYRA_TEST_UVLOOP=1 python -m unittest discover -s tests -v` mit Python 3.14 und temporären SQLite-Dateien. Fünf Integrationstests erfolgreich. Die Shell-Umgebung blockierte Socket-I/O, weshalb der Testclient mit uvloop und bereits lokal verfügbaren Python-Paketen lief.
- `node --check static/app.js` und `python -m compileall -q app tests` erfolgreich.
- Die Integrationssuite prüft drei echte OFD-Varianten, Dry-Run, Wiederholung, Quelländerungen mit lokalen Overrides, abgelehnte UUID-Duplikate, Suche und Filter, atomare Serienerfassung, Restmenge und Lagerort, einen neuen App-Lebenszyklus über dieselbe Datenbankdatei sowie gleichzeitige NFC-Zuordnungen, Tag-Wechsel und Verlauf.

## Auf GitHub Actions ausgeführt

- Python 3.12 mit je fünf erfolgreichen Integrationstests auf SQLite und PostgreSQL 17. Docker Compose startete beide Dienste mit Healthchecks. Nach dem Neustart von PostgreSQL und API blieben die beiden zuvor per HTTP angelegten Spulen erhalten. [Erster Lauf](https://github.com/skords83/veyra/actions/runs/47587299105)
- Vollständiger OFD-Snapshot als Dry-Run, Schreibimport und Wiederholung auf PostgreSQL 17. Die Abdeckung blieb gleich, der Import meldete keine abgelehnten Zeilen. Der Wiederholungslauf meldete 16.071 unveränderte Varianten und keine Neuanlagen oder Updates. [Importprotokoll](https://github.com/skords83/veyra/actions/runs/47587418939/job/145885607632#step:9:1)

- Chromium mit Playwright bei 390 und 1440 Pixeln Breite. Geprüft wurden Katalogsuche, Serienerfassung, Änderung der Restmenge, NFC-Zuordnung und Anzeige nach Reload. Danach stellte `pg_restore` den Custom-Dump in einer separaten Datenbank wieder her. Beide Datenbanken enthielten vier aktive Spulen. [Erfolgreicher Gesamtlauf](https://github.com/skords83/veyra/actions/runs/47587705119)

## Lokale Abnahme

1. Compose starten und `/health` öffnen. Einen OFD-Dry-Run prüfen, importieren und den Import wiederholen. Die Wiederholung sollte für die erfolgreich importierten Daten unveränderte Varianten melden.
2. Nach `Jade White` suchen. Zwei Spulen mit ausgewählter Nennfüllmenge und Lagerort erfassen. Im Bestand zwei Einträge prüfen. Auf einer Spule die gemessene Restmenge ändern.
3. Im Katalog lokal einen Farbnamen ändern und den Snapshot erneut importieren. Den lokalen Namen im Katalog und Bestand prüfen.
4. Eine NFC-UID einer Spule zuordnen und auf der zweiten dieselbe UID eingeben. Den Konflikt prüfen. Die bestehende Verknüpfung lösen und die UID der zweiten Spule zuweisen.
5. Compose-Dienste neu starten. Spulen und geänderte Felder prüfen. Backup erstellen und in einer separaten Datenbank wiederherstellen.
6. Ansicht mit schmalem und breitem Browserfenster prüfen. Katalog per Tastatur durchsuchen und eine Spule erfassen. Ladefehler durch einen gestoppten API-Dienst prüfen.

## Verbleibende Einschränkungen

Podman konnte in der lokalen Sandbox sein Laufzeitverzeichnis nicht anlegen. Netzwerk-Sockets waren eingeschränkt. Die lokale Prüfung lief daher mit SQLite und HTTP über den ASGI-Testclient. Der vollständige OFD-Snapshot wurde auf GitHub Actions importiert. Die lokale Integrationssuite nutzt den dokumentierten Originalausschnitt. Die manuelle Browserabnahme bleibt offen.

Der Stand verwendet die FastAPI- und Compose-Grundidee des vorhandenen Prototyps. GitHubs `main` enthielt nur die Projektgrundlagen, das lokale Verzeichnis enthielt den separaten Prototyp und kein nutzbares Git-Metadatenverzeichnis. Eine Prototyp-ZIP wurde nicht bereitgestellt. Deployment auf Loki, Hardware und Druckerintegration bleiben offen.

## Lokale Farbvarianten

- `python -m unittest discover -s tests -v` bestand lokal mit sechs SQLite-Tests. Der neue Test prüft parallele Dublettenversuche, die gemeinsame Produktlinien-ID, unveränderte OFD-Daten und Spulen sowie den erneuten Import mit einer inzwischen von OFD gelieferten gleichnamigen Farbe.
- `node --check static/app.js` bestand. `python tests/browser_smoke.py` bestand lokal mit Chromium gegen eine temporäre SQLite-Instanz mit OFD-Fixture. Die neue Strecke prüft bei 390 und 1440 Pixeln Dublettenmeldung, unmittelbar folgende Spulenerfassung, Quellenfilter, Live-Vorschau und Speicherung des HEX-Werts.
- Der CI-Workflow führt dieselben Integrationstests zusätzlich auf PostgreSQL im Compose-Stack aus und prüft die Sicherung und Wiederherstellung des Bestands inklusive der beiden neuen Browser-Testspulen.

## Meilenstein 2

- `python -m unittest discover -s tests -v` bestand lokal mit sieben SQLite-Tests. Der neue Test prüft ungültige Gewichte, unbekannte Restmenge, 0 g, getrennte Spulen derselben Variante, Archivierung und erhaltene NFC-Zuordnungen.
- `python tests/browser_smoke.py` bestand mit Chromium gegen eine temporäre SQLite-Instanz mit OFD-Fixture bei 390 und 1440 Pixeln. Geprüft wurden erfolgreiche Dialogabschlüsse, ein offener Dialog bei API-Validierungsfehlern, Schutz vor erneutem Submit während einer laufenden Anfrage, Bestandsfilter, absteigende Restmengen, Archivansicht sowie die bestehende Strecke für lokale Farbvarianten.
- `node --check static/app.js`, `actionlint` und `git diff --check` bestanden. PostgreSQL 17, Docker Compose und Backup-Wiederherstellung werden im GitHub-Actions-Lauf geprüft.

## Meilenstein 3.1

- `/tmp/veyra-color-env/bin/python -m unittest discover -s tests -v` bestand lokal mit 13 SQLite-Integrationstests. Enthalten sind Mehrfachauswahl, Entfernen, Ablehnung ungültiger Kennungen ohne Teiländerung, ein Neustart des App-Lebenszyklus, OFD- und lokale Katalogeinträge, globale Suche in Kombination mit Filtern sowie Trefferzahlen über mehrere Seiten.
- `VEYRA_BROWSER_URL=http://127.0.0.1:18787 VEYRA_CHROMIUM_PATH=/usr/bin/chromium /tmp/veyra-color-env/bin/python tests/browser_smoke.py` bestand lokal mit dem vollständigen OFD-Snapshot `dataset-v2026.12.04` in SQLite. Die neue Strecke prüft Einstellungen und Katalog bei 390, 800 und 1440 Pixeln, einschließlich Browserwechsel, Historie, Suche, Katalogumschaltung, Paginierung und horizontalem Überlauf.
- `node --check static/app.js` und `git diff --check` bestanden. Der bestehende GitHub-Actions-Workflow prüft zusätzlich PostgreSQL 17 und die Präferenzen nach einem Neustart beider Compose-Dienste. Der Geräte-Simulator und die Backup-Prüfung bleiben Teil desselben Laufs.

## Geräteverwaltung — 2026-12-06

Lokal gegen eine isolierte SQLite-Testinstanz auf `127.0.0.1:18787`:

- `uv pip install --python .venv/bin/python -r requirements-dev.txt playwright`
  installiert die fehlenden Testabhängigkeiten. Der erste Testversuch vor der
  Installation scheiterte am fehlenden `fastapi`.
- `.venv/bin/python -m unittest discover -s tests -v`: **18 Tests erfolgreich**.
  Enthält Upgrade von Schema 003 mit aktiven/widerrufenen Schlüsseln und einer
  bestehenden Messung, unveränderte Hashes/IDs/Historie, erneute Migration,
  Namensvalidierung, Widerruf, keine Schlüsselausgabe nach Registrierung,
  Zugriffstrennung und Geräteidentität ohne Veyra-Schlüssel.
- `node --check static/app.js` und `git diff --check`: erfolgreich.
- `VEYRA_BROWSER_URL=http://127.0.0.1:18787 VEYRA_CHROMIUM_PATH=/usr/bin/chromium .venv/bin/python tests/device_browser_smoke.py`:
  erfolgreich bei **390, 800 und 1440 px**. Registrierung inklusive Doppelsendeschutz,
  einmaliger Schlüsselanzeige und Leeren nach Escape, Umbenennen mit HTML als
  reinem Text, Neuladen, Widerruf/Abbruch, Navigation und Überlaufprüfung.
- `VEYRA_BROWSER_URL=http://127.0.0.1:18787 VEYRA_CHROMIUM_PATH=/usr/bin/chromium .venv/bin/python tests/browser_smoke.py`:
  bestehende Bestands-, Katalog- und Einstellungsabläufe erfolgreich.
- Geräteübersicht bei 390 und 1440 px anhand der Browser-Screenshots visuell geprüft.

PostgreSQL/Docker sind lokal nicht installiert. Dieselben Integrationstests laufen
im bestehenden PR-Workflow gegen PostgreSQL 17; der neue Geräte-Browsertest ist dort
ebenfalls eingebunden. Keine Hardwareprüfung, Firmwareänderung oder Bereitstellung
auf Loki durchgeführt.
