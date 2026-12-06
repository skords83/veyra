# Backup und Wiederherstellung

Führe die Befehle im lokalen Compose-Projekt aus. Der Dump enthält den vollständigen Bestand mit Quellverweisen, Feldänderungen, NFC-Verlauf und Migrationstand. Bewahre ihn mit Zugriffsschutz auf.

## Backup

```bash
umask 077
docker compose exec -T db pg_dump -U veyra -d veyra --format=custom > veyra.dump
docker compose exec -T db pg_restore --list < veyra.dump
```

## Probe-Wiederherstellung in eine neue Datenbank

```bash
docker compose exec -T db createdb -U veyra veyra_restore
docker compose exec -T db pg_restore --exit-on-error --single-transaction \
  -U veyra -d veyra_restore < veyra.dump
docker compose exec -T db psql -U veyra -d veyra_restore -c \
  'SELECT count(*) FROM spools WHERE deleted_at IS NULL;'
```

Vergleiche Anzahl und stichprobenartig Lagerort, Restmenge und Tag-Zuordnungen mit deinem Backup-Stand. Für einen App-Test kannst du die Wiederherstellung über `docker compose run -e POSTGRES_DB=veyra_restore -p 127.0.0.1:8788:8000 api` separat öffnen. Stoppe den Testcontainer danach. Eine dauerhafte Umschaltung auf die geprüfte Datenbank erfordert einen entsprechenden Wert für `POSTGRES_DB` im API-Dienst. Sichere die vorhandene Datenbank vor der Umschaltung.
