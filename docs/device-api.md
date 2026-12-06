# Geräte-API für NFC und Waage

Die API unter `/api/devices/v1` ist für eigenständige Erfassungsgeräte im lokalen Netz gedacht. Ein Gerät sendet bei jeder Anfrage `Authorization: Bearer <Geräteschlüssel>`. Die interaktiven Schemata sind in der laufenden Testinstanz unter `/docs` verfügbar.

## Geräte im Browser verwalten

Öffne **Einstellungen → Geräte** (`/#einstellungen/geraete`). Die Übersicht zeigt
Name, Typ, Freigabestatus, Geräte-ID und Verbindungsmethode. Nur Filamentwaagen
können registriert werden. Drucker sind noch nicht angebunden.

Bei der Registrierung wird ein zufälliger Schlüssel mit 256 Bit Entropie erzeugt
und einmal angezeigt. Kopiere ihn oder übernimm ihn manuell in die Waage. Beim
Schließen des Dialogs (auch Escape) wird das Feld geleert. Der Browser speichert
ihn nicht in Local Storage, Session Storage oder URLs. Antworten der Verwaltung
tragen `Cache-Control: no-store`; ausschließlich die Erstellungsantwort enthält
den Klartext. Nach einem verlorenen Erstellungs-Response: Übersicht neu laden,
das neu angelegte Gerät widerrufen und erneut registrieren. Es gibt keinen
Schlüsselabruf und keine automatische Wiederholung der Registrierung.

Umbenennen ändert keine Identität oder Zugriffsrechte. Widerrufen erfordert eine
Bestätigung, sperrt alle Verbindungen und Schlüssel und erhält die Messhistorie.
Ein Widerruf lässt sich gefahrlos wiederholen; Reaktivierung ist nicht vorgesehen.
„Registriert“ bedeutet freigegeben, nicht online.

| Browserendpunkt | Eingabe | Ergebnis |
| --- | --- | --- |
| `GET /settings/devices` | | Geräte mit Verbindungen, ohne Schlüssel oder Hashes |
| `POST /settings/devices` | `{"name":"Waage am Drucktisch"}` | `device` und einmalig `api_key` (201); ausschließlich Filamentwaagen |
| `PATCH /settings/devices/{id}` | `{"name":"Neuer Name"}` | Umbenanntes Gerät |
| `POST /settings/devices/{id}/revoke` | | Widerrufenes Gerät |

Namen müssen nach Entfernen äußerer Leerzeichen 1–120 Zeichen haben. Unbekannte
Felder werden abgelehnt (422), unbekannte Geräte liefern 404.

### Vertrauensgrenze

Diese Endpunkte gehören zur bereits lokal vertrauenswürdigen Browseroberfläche,
nicht zur Geräte-API. Sie führen keine neue Benutzeranmeldung ein. Ein
Authorization-Header wird hier mit 403 abgewiesen; fremde Browser-Origin- und
Cross-Site-Anfragen ebenfalls. Das ersetzt keine Netztrennung: Ein Client im
vertrauenswürdigen Browsernetz kann den Header weglassen. Deshalb darf ein
Gerätezugang ausschließlich `/api/devices/v1/` freigeben, niemals `/settings/`,
die übrige Browser-API oder die gesamte Anwendung. Bei Reverse-Proxies muss die
rekonstruierte externe Origin stimmen (Host/Scheme, nur vertrauenswürdige
Forwarded-Header). Auf Loki wird hierfür durch diese Änderung nichts umgestellt.

## Gerät per CLI registrieren

Führe die Befehle mit Datenbankzugriff in der gewünschten Testinstanz aus.

```bash
docker compose exec -T api python -m app.device_keys create 'Filamentwaage'
docker compose exec -T api python -m app.device_keys list
docker compose exec -T api python -m app.device_keys revoke <Geräte-ID>
```

Der zufällige Schlüssel erscheint einmal beim Erstellen. Die Datenbank speichert seinen SHA-256-Hash und die Zuordnung zur Geräteverbindung. Die Geräteidentität besitzt Name und Widerrufszeitpunkt. Für einen Schlüsselwechsel legst du einen neuen Schlüssel an und widerrufst den alten. Frühere Messungen bleiben der ursprünglichen Geräte-ID zugeordnet. Ein anderes Gerät kann deren Vorschläge nicht abrufen oder entscheiden.

Halte Schlüssel aus Git und Logs fern. Die Standardbindung des Entwicklungs-Compose bleibt auf Loopback. Verwende für ein physisches Gerät im LAN einen geschützten Zugriff mit TLS, damit der Bearer-Schlüssel auf dem Netzwerkweg geschützt ist. Der Schlüssel berechtigt zur Geräte-API einschließlich NFC-Zuordnung. Gib bei einer späteren LAN-Anbindung am Gerätezugang nur `/api/devices/v1/` frei. Die Browserendpunkte behalten ihre bestehende Zugriffsgrenze und benötigen keinen Geräteschlüssel.

## Endpunkte

| Methode und Pfad relativ zu `/api/devices/v1` | JSON-Eingabe | Ergebnis |
| --- | --- | --- |
| `POST /nfc/lookup` | `{"uid":"04:BE:EF:22"}` | Aktive Spule mit `id`, `nfc_assignment_id`, Filament, Lagerort, Zustand und Gewichten |
| `PUT /spools/{spool_id}/nfc` | `{"uid":"04:BE:EF:22"}` | `spool_id` und normalisierte `uid` |
| `POST /measurements` | `request_id` (UUID), `assignment_id` (UUID aus `nfc_assignment_id`), `gross_weight_g` (JSON-Zahl) | Gespeicherter Messvorschlag mit Messungs-ID |
| `GET /measurements/{measurement_id}` | | Aktueller Stand der eigenen Messung |
| `POST /measurements/{measurement_id}/decision` | `{"decision":"confirm"}` oder `{"decision":"discard"}` | Endgültiger Stand der Messung |

Verwende beim Zuordnen eine bewusst gewählte vorhandene Spulen-ID. Dieselbe UID kann nur eine offene Zuordnung haben. Eine neue UID für die ausgewählte Spule beendet deren vorige Zuordnung. Archivierte Spulen sind für Geräte nicht mehr auffindbar. Ihre bestehende UID-Reservierung bleibt erhalten, wie in der Bestandsverwaltung. Ein unbekannter Scan liefert HTTP 404. Die Suche und die Messendpunkte erzeugen keine Spule. Trennzeichen in NFC-UIDs und Groß-/Kleinschreibung werden wie in der Browseranwendung normalisiert.

## Messung und Wiederholungen

1. Lies den NFC-Tag und speichere die zurückgegebene `nfc_assignment_id`. Eine Zuordnung ist an genau eine physische Spule gebunden.
2. Erzeuge eine UUID als `request_id`. Übertrage sie mit der Zuordnungs-ID und dem Bruttogewicht in Gramm. Die API akzeptiert 0 bis 2.000 g brutto. Für eine Berechnung muss das Leergewicht bereits an der Spule gepflegt sein. Die Differenz muss im Bereich von 0 bis zur Nennfüllmenge liegen.
3. Zeige `gross_weight_g`, `tare_weight_g` und `proposed_remaining_weight_g` sowie den Status `pending` an. Bei einem Timeout sende dieselbe UUID mit denselben Daten erneut. Die API liefert den gespeicherten Stand, auch wenn dieser bereits entschieden wurde. Dieselbe UUID mit abweichenden Daten führt zu HTTP 409.
4. Übermittle erst nach einer ausdrücklichen Bedienhandlung `confirm` oder `discard`. Wiederhole bei einem Timeout dieselbe Entscheidung für dieselbe Messungs-ID oder frage deren Status ab. Eine entgegengesetzte Entscheidung nach Abschluss führt zu HTTP 409.
5. Bestätigung und Bestandsänderung laufen in einer Transaktion. Hat sich die Spule zwischenzeitlich geändert, verlangt die API eine neue Messung. Das gilt auch bei geänderter NFC-Zuordnung. Bei einer Archivierung fehlt die aktive Spule und die Bestätigung liefert 404.

Ein Messdatensatz enthält Geräte-ID, Anforderungs-ID, Spulen-ID, NFC-Zuordnung, die verwendeten Gewichte, Erfassungszeit, Status und Entscheidungszeit. Nach Bestätigung enthält er zusätzlich die vorherige Restmenge. `previous_remaining_weight_g: null` bedeutet bei `confirmed`, dass die frühere Restmenge unbekannt war. Die Bestätigung verändert Restmenge und Änderungszeit der Spule. Zustand und Archivstatus sind davon unabhängig.

| HTTP | Behandlung am Gerät |
| --- | --- |
| 401 | Schlüssel prüfen oder neu provisionieren |
| 404 | Tag, Spule, Zuordnung oder Messung nicht verfügbar |
| 409 | Anforderungs-UUID mit abweichenden Daten wiederverwendet, bereits entschiedene Messung, inzwischen geänderte Spule oder NFC-Zuordnung, fehlendes Leergewicht oder belegter Tag. Die Antwort enthält die konkrete Ursache. |
| 422 | UID, UUID, Eingabefelder oder Gewicht prüfen |

## Simulator

Der Simulator benötigt Python und eine erreichbare Testinstanz. Lege darin über den Browser eine Spule mit bekanntem Leergewicht an. Der Simulator fragt den Schlüssel verdeckt ab, wenn `VEYRA_DEVICE_KEY` nicht gesetzt ist.

```bash
python -m app.device_simulator lookup 04:BE:EF:22
python -m app.device_simulator assign <Spulen-ID> 04:BE:EF:22
python -m app.device_simulator weigh 04:BE:EF:22 850
python -m app.device_simulator resume <Messungs-ID>
```

`weigh` zeigt Bruttogewicht, Leergewicht und vorgeschlagene Restmenge. `b` bestätigt, `v` verwirft und die Eingabetaste lässt den Vorschlag offen. `resume` öffnet den gespeicherten Stand. Vor dem Senden zeigt `weigh` den vollständigen `retry`-Aufruf mit der ursprünglichen UUID und Zuordnung an. So lässt sich auch ein Verbindungsabbruch beim Erstellen des Vorschlags sicher wiederholen. Für eine andere Testinstanz kann vor dem Unterbefehl `--url` angegeben werden.
