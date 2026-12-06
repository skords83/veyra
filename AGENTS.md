# Codex instructions — Veyra

## Mission
Build a reliable, self-hosted filament catalog and spool inventory with a premium, calm, responsive UI. The name Veyra is provisional. Communicate technical progress in German.

## Confirmed decisions
- Deploy on the user's server **Loki**, not Odin, using Docker Compose and PostgreSQL 17.
- Product/catalog entries are distinct from physical spool instances. NFC tags are linked to spools, not products.
- Catalog data is stored locally. Imported data has provenance, timestamps, stable source identifiers and never silently overwrites user overrides.
- Initial use: approximately 40 spools, mainly SUNLU and eSUN, with some Bambu Lab. Support unknown manufacturers and manual products.
- Initial workflows: catalog search, add spool, batch entry, manual weight update, location, NFC association as a model/API; hardware connection is later.
- Future hardware: WT32-SC01 Plus (ESP32-S3 3.5-inch 480x320), PN532, NTAG215 stickers on spool flange, separate HX711 + 5kg load-cell scales, optional Waveshare 7-inch dashboard.
- Future Bambu A1/H2C + AMS 2 Pro monitoring and automatic consumption, not phase-1 blockers.
- Design: refined, restrained dark UI with dark gray and orange accents; mobile-friendly; no generic admin dashboard.

## Engineering expectations
1. Inspect repository and any imported prototype before coding; do not assume the previous 0.1 ZIP is correct.
2. Prefer incremental, testable changes in focused pull requests. Add migrations, validation, meaningful tests and concise docs.
3. No fabricated manufacturer products, colors, profiles, API endpoints, coverage counts or licenses.
4. Verify data source terms and downloadable formats before implementing import. Do not scrape a website without permission.
5. Keep manufacturer recommendations separate from printer-specific slicer profiles. Do not claim compatibility without evidence.
6. Model quantities and units explicitly (g, mm, etc.). Never conflate nominal spool fill and measured remaining filament.
7. Protect public-facing endpoints; do not publish secrets, credentials or user data. Provide an .env.example only.
8. For NFC: enforce unique active tag assignment, handle tag replacement and conflict errors; do not assume UID-only authentication is secure.
9. Keep external identifiers namespaced by source and deduplicate conservatively. Ambiguous matches require review.
10. Do not deploy to Loki, expose services, or change external infrastructure without explicit approval.
11. Record actual test commands and results. Distinguish implemented from planned features.

## Execution priorities
Start with the first milestone in docs/roadmap.md: verify data source and license, build schema/migrations, import adapter and integration tests, API for catalog search and spool creation, then a polished functional UI. If blocked by a genuine product decision, document options and ask; otherwise choose sound engineering defaults.
