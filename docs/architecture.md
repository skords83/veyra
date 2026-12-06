# Architecture — initial direction

## Runtime
- Loki: Docker Compose services for application/API and PostgreSQL 17.
- Browser-based responsive application, optionally installable as a PWA.
- Backend API with validation, migrations, tests and structured error responses.
- Keep hardware and printer adapters isolated from the core inventory domain.

## Domain entities
- **Manufacturer**: canonical name, aliases, source references.
- **Filament product**: manufacturer, product line, material family/variant, optional SKU; no invented variants.
- **Color variant**: exact marketed name, optional color code/hex (only if supported by source), source identity.
- **Physical spool**: UUID, selected variant, nominal initial filament mass, remaining mass, location, condition, timestamps.
- **NFC tag assignment**: tag UID, spool UUID, status/history; unique active assignment.
- **Source record**: source, external ID, fetched/updated timestamps, payload or normalized checksum, attribution.
- **User override**: field-level edits retained across catalog updates.
- **Printer/slicer profile** (later): device, nozzle, material/profile source, settings, inheritance metadata.

## Import
1. Confirm Open Filament Database distribution, license and stable identifiers from upstream.
2. Download or accept an explicit snapshot; validate schema and checksums where available.
3. Stage and normalize products and variants with source provenance.
4. Match only on trustworthy identifiers; surface ambiguous duplicates for review.
5. Apply an idempotent upsert transaction. Preserve user overrides and manually created records.
6. Log import counts, rejected records and errors; provide dry-run and repeat-run tests.
7. Evaluate SpoolmanDB only as a secondary source. Keep Bambu Studio profiles separate from catalog identity.

## Invariants
- A spool is not a product and can have its own measured weight.
- Tag UID must not be actively assigned to two spools.
- Catalog sync must not destroy manually entered data.
- Color names, manufacturer aliases and product lines must not be collapsed by loose text matching.
- Printer temperature/speed settings are profile-specific, not universal facts about a color.

## Security and operations
Secrets via environment, no credentials committed; restrict access by default; health checks, DB backups and restore instructions before production deployment. Hardware, remote access and automatic consumption are out of scope for milestone 1.

## Verwalten physischer Spulen

- Die Bestandsansicht filtert und sortiert die geladenen Spulen im Browser. `GET /spools` liefert aktive Spulen und `GET /spools?archived=true` archivierte Spulen mit `archived_at`.
- `PATCH /spools/{id}` aktualisiert ausschließlich `remaining_weight_g` und den Änderungszeitpunkt. Die Grenze zur Nennfüllmenge wird innerhalb der Schreibtransaktion geprüft. `PUT /spools/{id}` bleibt für vollständige Änderungen verfügbar.
- `POST /spools/{id}/archive` nutzt das bestehende Feld `deleted_at`. Der Aufruf kann wiederholt werden und behält aktive NFC-Zuordnungen sowie deren Verlauf. Frühere per `DELETE` entfernte Spulen erscheinen ebenfalls im Archiv. `DELETE` behält sein bisheriges Verhalten und beendet die aktive NFC-Zuordnung.
- Es ist keine Datenbankmigration erforderlich. OFD, lokale Varianten und bestehende Compose-Volumes verwenden weiter dieselben Tabellen und Daten.
