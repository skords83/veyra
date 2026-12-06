# Roadmap

## Milestone 1 — usable local inventory
- [ ] Inspect and test the previous prototype if supplied; keep only sound parts.
- [ ] Verify primary catalog source, distribution format, license, attribution, and actual SUNLU/eSUN/Bambu Lab coverage.
- [ ] Docker Compose, backend, PostgreSQL, migrations, health checks and .env.example.
- [ ] Manufacturer / product / color / spool / source / override / NFC assignment schema.
- [ ] Reproducible, idempotent import with dry-run, audit and deduplication safeguards.
- [ ] Catalog browse/search/filter and manual product creation.
- [ ] Spool create/edit, measured remaining weight, storage location, batch entry and optional NFC linking through API.
- [ ] Responsive, polished UI with functional empty/loading/error states.
- [ ] Automated tests, setup docs, backup/restore docs, manual acceptance checklist.

**Acceptance:** a fresh local deployment can import verified data, find a real filament, create multiple distinct spools, retain manual edits after reimport, reject duplicate active NFC links, and recover from restart with data intact.

## Milestone 2 — inventory management
- [x] Responsive spool cards, search, filters and sorting.
- [x] Individual edits, quick remaining-weight entry and read-only archive.
- [x] Save dialogs close on success and remain open on errors.
- [x] Regression coverage and manual GitHub Actions trigger for GHCR publishing.

## Milestone 3 — hardware and printer awareness
- PN532 / ESP32 console, separate scales, scan-and-weigh workflow.
- Bambu A1 and H2C, AMS 2 Pro monitoring (subject to verified integrations).
- Print profiles as a distinct layer; humidity/drying where available.

## Milestone 4 — consumption and automation
- Reliable per-print consumption including purge, spool switches and correction history.
- Cost, analytics and automations.

## Deferred decisions
- Final project name and branding.
- Precise frontend framework and backend implementation language: Codex may propose justified defaults after inspecting prototype.
- External catalog import specifics pending source verification.
- Whether remote access/authentication is needed beyond trusted local deployment.
