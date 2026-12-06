# Veyra

Lokaler Filamentkatalog und Bestand für physische 3D-Druck-Spulen. Der erste Entwicklungsstand bietet Katalogsuche, manuelle Filamente, Serienerfassung, gemessene Restmengen, Lagerorte und NFC-Zuordnungen.

## Lokal mit Docker Compose starten

Voraussetzungen sind Docker mit Compose v2 und ein freier lokaler Port.

```bash
cp .env.example .env
# In .env ein langes zufälliges POSTGRES_PASSWORD setzen.
docker compose up -d --build --wait
```

Die Oberfläche läuft unter `http://127.0.0.1:8787/`. `/health` prüft die Datenbankverbindung und `/docs` zeigt die API. Der API-Port ist an Loopback gebunden und PostgreSQL bleibt im Compose-Netz. Veyra verwendet in diesem Meilenstein den lokalen Rechner als Vertrauensgrenze und hat keine Konten oder Anmeldung.

Die Anwendung wendet SQL-Migrationen beim Start an. Das benannte Volume `pgdata` enthält den Bestand. `docker compose down` behält das Volume. Der lokale Prototyp 0.1 war ein separater Stand mit eigener Tabellenstruktur. Für diesen Entwicklungsstand ein frisches Volume verwenden. Eine Konvertierung von Prototyp-Daten ist offen.

## Katalogdaten einlesen

```bash
revision=dataset-v2026.12.04
git clone --depth 1 --branch "$revision" https://github.com/SimplyPrint/open-filament-database.git ofd-snapshot
snapshot="$(realpath ofd-snapshot)"
docker compose run --rm --no-deps -T -v "$snapshot:/snapshot:ro" api \
  python -m app.import_ofd /snapshot --revision "$revision" --dry-run
docker compose run --rm --no-deps -T -v "$snapshot:/snapshot:ro" api \
  python -m app.import_ofd /snapshot --revision "$revision"
```

Die Vorschau benötigt das durch den App-Start angelegte Schema. Der Import gibt einen JSON-Bericht mit Abdeckung, neuen, aktualisierten und unveränderten Varianten sowie Einträgen zur Prüfung aus. Fehlerhafte Zeilen werden ausgelassen, gültige Varianten gemeinsam geschrieben. Ein Bericht mit abgelehnten Zeilen liefert Exitcode 2. Die Anwendung startet mit leerem Katalog und legt keine Beispieldaten an. [Datenquellen und Importregeln](docs/catalog-sources.md)

## Entwicklung

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check static/app.js
VEYRA_SQLITE_PATH=veyra-dev.sqlite uvicorn app.main:app --port 8787
```

Die Tests verwenden standardmäßig temporäre SQLite-Dateien. Mit `VEYRA_TEST_POSTGRES_DSN` laufen sie gegen PostgreSQL und legen dort pro Test ein eigenes Schema an. Verwende dafür eine leere lokale Testdatenbank mit Recht zum Anlegen von Schemas. [Testprotokoll und Abnahme](docs/verification.md) · [Backup und Wiederherstellung](docs/operations.md)
