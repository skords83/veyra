# Testprotokoll

## Ausgeführt

- `PYTHONPATH=/tmp/veyra-site VEYRA_TEST_UVLOOP=1 python -m unittest discover -s tests -v` mit Python 3.14 und temporären SQLite-Dateien. Fünf Integrationstests erfolgreich. Die Shell-Umgebung blockierte Socket-I/O, weshalb der Testclient mit uvloop und bereits lokal verfügbaren Python-Paketen lief.
- `node --check static/app.js` und `python -m compileall -q app tests` erfolgreich.
- Die Integrationssuite prüft drei echte OFD-Varianten, Dry-Run, Wiederholung, Quelländerungen mit lokalen Overrides, abgelehnte UUID-Duplikate, Suche und Filter, atomare Serienerfassung, Restmenge und Lagerort, einen neuen App-Lebenszyklus über dieselbe Datenbankdatei sowie gleichzeitige NFC-Zuordnungen, Tag-Wechsel und Verlauf.

## Lokale Abnahme

1. Compose starten und `/health` öffnen. Einen OFD-Dry-Run prüfen, importieren und den Import wiederholen. Die Wiederholung sollte für die erfolgreich importierten Daten unveränderte Varianten melden.
2. Nach `Jade White` suchen. Zwei Spulen mit ausgewählter Nennfüllmenge und Lagerort erfassen. Im Bestand zwei Einträge prüfen. Auf einer Spule die gemessene Restmenge ändern.
3. Im Katalog lokal einen Farbnamen ändern und den Snapshot erneut importieren. Den lokalen Namen im Katalog und Bestand prüfen.
4. Eine NFC-UID einer Spule zuordnen und auf der zweiten dieselbe UID eingeben. Den Konflikt prüfen. Die bestehende Verknüpfung lösen und die UID der zweiten Spule zuweisen.
5. Compose-Dienste neu starten. Spulen und geänderte Felder prüfen. Backup erstellen und in einer separaten Datenbank wiederherstellen.
6. Ansicht mit schmalem und breitem Browserfenster prüfen. Katalog per Tastatur durchsuchen und eine Spule erfassen. Ladefehler durch einen gestoppten API-Dienst prüfen.

## Verbleibende Einschränkungen

Podman konnte in der lokalen Sandbox sein Laufzeitverzeichnis nicht anlegen. Netzwerk-Sockets waren eingeschränkt. Die lokale Prüfung lief daher mit SQLite und HTTP über den ASGI-Testclient. Der vollständige OFD-Snapshot war als Download in der Shell nicht verfügbar. Die Abdeckung wurde am veröffentlichten Git-Baum geprüft, die Tests nutzen den dokumentierten Originalausschnitt. Manuelle Browserabnahme sowie Backup und Restore wurden hier nicht ausgeführt.

Der Stand verwendet die FastAPI- und Compose-Grundidee des vorhandenen Prototyps. GitHubs `main` enthielt nur die Projektgrundlagen, das lokale Verzeichnis enthielt den separaten Prototyp und kein nutzbares Git-Metadatenverzeichnis. Eine Prototyp-ZIP wurde nicht bereitgestellt. Deployment auf Loki, Hardware und Druckerintegration bleiben offen.
