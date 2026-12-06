# Veyra

Self-hosted filament inventory and spool management for 3D printing. **Working title; project is in planning/early prototype stage.**

## Goal

A polished, responsive web application to catalog filament products, manage individual spools and their remaining weights, and eventually integrate NFC/scale hardware and Bambu Lab printers.

## Initial scope

- Local product catalog with source provenance and user overrides
- Manufacturer, product line, material, color and printing recommendations as separate concepts
- Individual spools, locations, weight and optional NFC association
- Fast search and repeatable batch spool entry
- Docker Compose deployment targeting Loki with PostgreSQL

See [architecture](docs/architecture.md), [roadmap](docs/roadmap.md) and [agent instructions](AGENTS.md). No production deployment is implemented or verified yet.
