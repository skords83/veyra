# First Codex work package

Implement **Milestone 1** as an end-to-end usable development build. Work in a feature branch and open a PR. Do not deploy to Loki.

1. Audit repository and inspect prototype 0.1 only if the ZIP is actually provided to Codex; do not infer its contents.
2. Verify primary catalog source (Open Filament Database): actual URL, license, available formats, schema and realistic coverage for SUNLU/eSUN/Bambu Lab. Record findings with source links in docs/catalog-sources.md. If access or license is unclear, keep a fixture-based adapter and clearly mark unresolved.
3. Implement schema, migrations, Compose configuration, health checks and test fixtures.
4. Implement import with staging, provenance, conservative matching, dry-run, idempotence and override preservation.
5. Implement catalog search and spool CRUD with weight/location and unique active NFC assignment. Validate errors.
6. Build a high-quality responsive web UI for searching products and entering multiple spools quickly; use real API data.
7. Add integration tests for repeat imports, edits surviving sync, duplicate tags, and persistence across restarts.
8. Document setup, test results, backup and restore, and any open decisions.

Avoid speculative APIs, fabricated products, hard-coded sample records presented as real catalog entries, or unsupported deployment claims. Prefer complete vertical slices over placeholders. Report what actually works and what remains.
