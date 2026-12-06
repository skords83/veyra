# Katalogquellen

## Open Filament Database

Geprüft wurde der veröffentlichte Tag `dataset-v2026.12.04`. Die Open Filament Database wird von SimplyPrint und Community-Beiträgen gepflegt. Der Lizenzhinweis bleibt mit den weitergegebenen Daten erhalten. Veyra zeigt die Attribution in der Oberfläche und liefert den Originalhinweis mit. Markenlogos sind vom Import ausgenommen. [Release](https://github.com/SimplyPrint/open-filament-database/releases/tag/dataset-v2026.12.04) · [Upstream-Lizenz](https://github.com/SimplyPrint/open-filament-database/blob/dataset-v2026.12.04/LICENSE) · [Lizenzkopie](open-filament-database.LICENSE)

OFD veröffentlicht Quell-JSON im Git-Repository, statische JSON-Endpunkte, relationale CSV-Dateien und Bulk-Downloads als JSON, NDJSON und SQLite. Der Adapter liest den Git-Quellbaum. Die v1-API liefert teils anders erzeugte IDs, daher verwendet Veyra ausschließlich das `uuid`-Feld der Quelldateien. [API und Downloads](https://api.openfilamentdatabase.org/) · [Datenstruktur und UUID-Regeln](https://github.com/SimplyPrint/open-filament-database/blob/dataset-v2026.12.04/docs/manual.md)

### Abdeckung des geprüften Tags

Die Zahlen stammen aus den vollständigen Git-Teilbäumen der drei Marken am gepinnten Tag. Gezählt wurden jeweils `material.json`, `filament.json` und `variant.json`. Das sind Dateianzahlen vor Importvalidierung. Der Dry-Run meldet die tatsächlich importierbaren Varianten pro Hersteller.

| Hersteller | Materialfamilien | Produktlinien | Varianten | Im Integrationstest importiertes Beispiel |
| --- | ---: | ---: | ---: | --- |
| [SUNLU](https://github.com/SimplyPrint/open-filament-database/tree/dataset-v2026.12.04/data/sunlu) | 13 | 62 | 582 | PLA · Black |
| [eSUN 3D](https://github.com/SimplyPrint/open-filament-database/tree/dataset-v2026.12.04/data/esun_3d) | 10 | 46 | 444 | PLA+ · Black |
| [Bambu Lab](https://github.com/SimplyPrint/open-filament-database/tree/dataset-v2026.12.04/data/bambu_lab) | 12 | 50 | 303 | PLA Basic · Jade White |

Der vollständige Import auf PostgreSQL 17 bestätigte 582 importierte Varianten aus 61 SUNLU-Produktlinien, 444 aus 45 eSUN-Produktlinien und 303 aus 49 Bambu-Lab-Produktlinien. Der Quellbaum enthält zusätzlich Produktlinien ohne Varianten. Über alle Hersteller meldete die Wiederholung 16.071 unveränderte Varianten. Der Import meldete keine abgelehnten Datensätze. [CI-Importprotokoll](https://github.com/skords83/veyra/actions/runs/47587418939/job/145885607632#step:9:1)

Die Test-Fixture enthält je eine Originalvariante samt Hersteller, Material und Produktlinie. Die Bestandsabdeckung für konkrete vorhandene Spulen hängt von deren Produkt- und Farbnamen ab.

### Importregeln

Der Adapter liest `data/<hersteller>/<material>/<produkt>/<farbe>/variant.json` und die zugehörigen Stammdaten. Er prüft für den lokalen Katalog benötigte Felder, UUIDs und Farbcodes. Bei mehrfarbigen Varianten bleibt das einzelne Farbfeld leer. Durchmesser, Größen und Slicer-Einstellungen bleiben im Upstream. Die Spulennennmenge wird bei der Erfassung eingegeben.

Jede importierte Variante erhält einen Quellverweis mit Revision, Pfad, Zeitstempeln und SHA-256 über die gelesenen Quellobjekte. Die Revision wird beim Aufruf übergeben. Git stellt für einen Checkout mit festem Tag oder Commit die Objektintegrität sicher. Der Befehl überprüft die übergebene Revision eines beliebigen Verzeichnisses nicht separat.

Wiederholungen derselben Revision überspringen unveränderte Datensätze. Lokale Feldänderungen liegen separat und haben Vorrang. Gleichnamige unabhängige Varianten bleiben getrennt und erscheinen im Prüfbericht. Doppelte UUIDs im Snapshot werden abgelehnt. Bekannte `moved_from`-Fälle erscheinen zur manuellen Prüfung und werden ausgelassen. Fehlende Varianten werden beim Abgleich nicht gelöscht. Jede Ausführung mit Schreibzugriff protokolliert ihren Bericht in `import_runs`.

Über **Farbe hinzufügen** angelegte Varianten verwenden die vorhandene Produktlinien-ID, einen eigenen Namensraum `local:` und die Quelle `local`. OFD-Importe lassen diese Variantendatensätze erhalten. Liefert eine spätere Revision einen gleichnamigen OFD-Eintrag, bleibt die lokale Variante samt ihrer Spulenzuordnungen bestehen. Der Import führt den OFD-Eintrag separat und meldet die Ähnlichkeit im Prüfbericht.

SpoolmanDB bleibt eine mögliche weitere Katalogquelle. Druckerprofile bleiben ein eigener Datenbereich für einen späteren Meilenstein.
