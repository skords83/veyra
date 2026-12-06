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

## Docker-Image manuell veröffentlichen

In GitHub unter **Actions → Inventory checks → Run workflow** den Branch **main** auswählen oder mit Schreibzugriff den Workflow per CLI starten:

```bash
gh workflow run checks.yml --ref main
```

Der Eintrag erscheint, sobald der Workflow mit `workflow_dispatch` auf dem Default-Branch liegt. Nach erfolgreicher Integration veröffentlicht ein manueller Lauf auf `main` im Repository `skords83/veyra` das AMD64-Image auf GHCR mit `latest` und dem laufbezogenen SHA-Tag. Die Veröffentlichung benötigt nur im Publish-Job Schreibrechte für Packages. Der Build-Workflow **Docker Image CI** erstellt ein lokales Testimage auf dem Runner. Für GHCR ist **Inventory checks** zuständig. Beide Workflows führen keine Bereitstellung aus.
