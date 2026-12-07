# Veyra

Lokaler Filamentkatalog und Bestand für physische 3D-Druck-Spulen. Veyra bietet Katalogsuche, lokale Farbvarianten, Serienerfassung und die Verwaltung einzelner Spulen mit Restmenge, Lagerort, Zustand und NFC-Zuordnung.

Die [Firmware für die 7-Zoll-Filamentwaage](firmware/README.md) hat ein eigenes Build- und Einrichtungsprojekt.

## Lokal mit Docker Compose starten

Voraussetzungen sind Docker mit Compose v2 und ein freier lokaler Port.

```bash
cp .env.example .env
# In .env ein langes zufälliges POSTGRES_PASSWORD setzen.
docker compose up -d --build --wait
```

Der API-Port `http://127.0.0.1:8787` bleibt intern; Browserzugriff erfolgt über HTTPS mit `VEYRA_PUBLIC_ORIGIN`. `/health` prüft die Datenbank; `/docs` und `/openapi.json` sind deaktiviert. Vor dem ersten Zugriff das Administratorkonto lokal einrichten: [Anmeldung, Migration und Wiederherstellung](docs/authentication.md). PostgreSQL bleibt im Compose-Netz.

Die Anwendung wendet SQL-Migrationen beim Start an. Das benannte Volume `pgdata` enthält den Bestand. `docker compose down` behält das Volume. Der lokale Prototyp 0.1 war ein separater Stand mit eigener Tabellenstruktur. Für diesen Entwicklungsstand ein frisches Volume verwenden. Eine Konvertierung von Prototyp-Daten ist offen.

## Installation mit Dockhand

Veyra veröffentlicht ein Image für `linux/amd64` unter `ghcr.io/skords83/veyra`. Nach bestandenen Integrationstests veröffentlicht GitHub Actions Builds von `main` unter `latest` und dem eindeutigen Tag `sha-<commit-sha>-<run-id>-<run-attempt>`. Jeder Versuch erhält einen eigenen Commit-Tag. `latest` verweist auf den zuletzt veröffentlichten Build.

1. Wähle in Dockhand eine Docker-Umgebung auf einem AMD64-Host. Lege unter **Stacks** einen Stack namens `veyra` an und füge [compose.dockhand.yaml](compose.dockhand.yaml) in den YAML-Editor ein.
2. Setze in den Umgebungsvariablen des Stacks ein langes, zufälliges `POSTGRES_PASSWORD`. Bei einem privaten GHCR-Paket hinterlege in Dockhand für `ghcr.io` den GitHub-Benutzernamen und einen klassischen Personal Access Token mit `read:packages`. Das GitHub-Konto braucht Lesezugriff auf das Paket. Ein öffentliches Paket lässt sich ohne Anmeldung ziehen.
3. Nach Freigabe den Stack bereitstellen, HTTPS-Proxy und `VEYRA_PUBLIC_ORIGIN` konfigurieren und das Administratorkonto über die Containerkonsole einrichten ([Anleitung](docs/authentication.md)). Der Bestand bleibt im unveränderten Stack-Volume `pgdata`. Ohne Initialisierung ist die Verwaltung gesperrt.

Für eine feste Version setze `VEYRA_IMAGE` auf `ghcr.io/skords83/veyra:sha-<commit-sha>-<run-id>-<run-attempt>` oder auf eine Referenz mit `@sha256:<digest>`. Um mit `latest` zu aktualisieren, aktiviere beim erneuten Deploy in Dockhand **Re-pull images** und **Force redeployment**. [Dockhand-Handbuch](https://dockhand.pro/manual/)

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

## Bevorzugte Filamentmarken

Unter **Einstellungen → Meine Filamentmarken** kannst du Hersteller aus dem importierten und lokalen Katalog suchen, mehrfach auswählen und aus der Auswahl entfernen. Mit **Speichern** übernimmt Veyra die Auswahl für die gesamte Installation. Alle Browser verwenden dieselben gespeicherten Marken beim nächsten Laden der Anwendung.

Beim Öffnen des Katalogs ist **Meine Marken** mit gespeicherten Favoriten aktiv, andernfalls **Alle Hersteller**. Du kannst jederzeit umschalten. Sobald du im Feld **Filament suchen** Text eingibst, durchsucht Veyra beide Bereiche und kennzeichnet Treffer mit **Meine Marken** oder **Übriger Katalog**. Hersteller-, Material- und Quellenfilter gelten weiter. Wenn du das Suchfeld leerst, gilt wieder die zuvor aktive Ansicht.

Die additive Migration `003_preferred_manufacturers` legt eine Zuordnungstabelle zwischen dem Einstellungsinhaber der Installation und stabilen Hersteller-IDs an. Der Bezug zu Produktlinien schließt lokale Farben ein. Die Filamentmarken lassen sich über `GET` und `PUT /settings/filament-brands` lesen und ersetzen. `GET /manufacturers` liefert die verfügbaren Hersteller. Bereits geöffnete Tabs übernehmen Änderungen anderer Browser nach dem Neuladen.

## Fehlende Farbe ergänzen

Suche im Katalog nach Hersteller, Produktlinie und Material, etwa **Creality Hyper ABS** mit dem Materialfilter **ABS**. Wähle bei einem Treffer **Farbe hinzufügen**. Gib den Farbnamen ein, etwa **Orange**, und lasse den Farbcode leer, wenn kein bestätigter HEX-Wert vorliegt. Sobald du einen gültigen Wert im Format `#RRGGBB` eingibst, erscheint die Vorschau. Nach dem Speichern öffnet sich die Spulenerfassung für die neue Variante. Du kannst sie schließen und später über **Erfassen** öffnen.

Mit dem Quellenfilter **Lokale Ergänzung** findest du selbst hinzugefügte Farben. Über **Farbcode ändern** kannst du den Code setzen, korrigieren oder leeren. Veyra prüft Farbnamen innerhalb derselben Produktlinie und behandelt Unterschiede bei Groß-/Kleinschreibung und Leerraum als Dublette. Mehrere Farben dürfen denselben HEX-Wert haben.

Die Ergänzung referenziert die vorhandene Produktlinie und verwendet das bestehende Datenbankschema. Für eine Installation des ersten Meilensteins genügt ein Update des API-Images mit dem vorhandenen `pgdata`-Volume. [Importregeln](docs/catalog-sources.md)

## Bestand verwalten

**Meine Spulen** zeigt jede physische Spule als eigene Karte. Suche und Filter lassen sich kombinieren. Die Sortierung nach Restmenge zeigt bekannte Werte absteigend und unbekannte Werte am Ende. Der Füllbalken setzt die gemessene Restmenge ins Verhältnis zur Nennfüllmenge.

Über **Restmenge ändern** öffnest du den Kurzdialog. Ein leeres Feld speichert „unbekannt“, während 0 g eine leere Spule bezeichnet. Über **Bearbeiten** änderst du unter anderem Lagerort und Zustand. Nach erfolgreichem Speichern schließt sich der Dialog und der Bestand wird aktualisiert.

Über **Bearbeiten → Spule archivieren** entfernst du eine Spule aus dem aktiven Bestand. Unter **Ansicht → Archiv** bleiben ihre Daten sichtbar. Eine zugeordnete NFC-UID bleibt der archivierten Spule zugeordnet und kann daher keiner weiteren Spule zugewiesen werden. Für eine geplante Wiederverwendung des Tags löse die Zuordnung vor dem Archivieren.

## Entwicklung

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check static/app.js
VEYRA_SQLITE_PATH=veyra-dev.sqlite python -m app.admin init
# TLS-Zertifikat lokal bereitstellen; Ursprung ohne abschließenden Slash.
VEYRA_SQLITE_PATH=veyra-dev.sqlite VEYRA_PUBLIC_ORIGIN=https://localhost:8787 \
  uvicorn app.main:app --port 8787 --ssl-certfile localhost.pem --ssl-keyfile localhost-key.pem
```

Die Tests verwenden standardmäßig temporäre SQLite-Dateien. Mit `VEYRA_TEST_POSTGRES_DSN` laufen sie gegen PostgreSQL und legen dort pro Test ein eigenes Schema an. Verwende dafür eine leere lokale Testdatenbank mit Recht zum Anlegen von Schemas. [Testprotokoll und Abnahme](docs/verification.md) · [Backup und Wiederherstellung](docs/operations.md)

## NFC-Waage vorbereiten

Der [Geräte-API-Leitfaden](docs/device-api.md) beschreibt Schlüsselverwaltung, Messvorschläge, Bestätigung und den Python-Simulator. Der [Bedienablauf für 800 × 480](docs/touch-workflow.md) dient als Vorlage für die spätere Touchoberfläche.

## Geräteverwaltung

Unter **Einstellungen → Geräte** lassen sich Filamentwaagen registrieren, umbenennen
und widerrufen. Neue API-Schlüssel werden einmalig angezeigt. Bestehende Schlüssel
und Messungen bleiben bei der additiven Migration erhalten. Druckeranbindungen
sind vorbereitet, aber noch nicht verfügbar. Bedienung, API und lokale
Vertrauensgrenze: [Geräteverwaltung](docs/device-api.md).

Waveshare-Einrichtung: [WLAN-Portal und QR-Kopplung](docs/pairing.md). Standardmäßig deaktiviert; Freischaltung setzt den geschützten Administrationszugang voraus.
