# Bedienablauf der Filamentwaage (800 × 480)

Geplant ist ein separates Gerät im lokalen Netz mit ESP32-S3, 7-Zoll-Touchdisplay im Querformat, PN532, NAU7802, 2-kg-Wägezelle und 5-V-Stromversorgung. Veyra stellt auf Loki die Daten und die Bestätigungslogik bereit.

| Bildschirm | Inhalt | Nächste Aktion |
| --- | --- | --- |
| Start | Verbindungsstatus und Aufforderung „NFC-Tag anhalten“. Der Hauptbereich bleibt für den aktuellen Schritt frei. | Auf Tag warten |
| NFC-Erkennung | „Tag erkannt“ und laufende Suche. Ein wiederholt gelesener Tag löst im selben Vorgang keine weiteren Anfragen aus. | Bei Treffer Spulendetails öffnen, sonst Fehlermeldung anzeigen |
| Spule | Hersteller, Filament, Farbe, Lagerort, aktuelle Restmenge und bekanntes Leergewicht. Unbekannte Werte sind gekennzeichnet. | Spule auflegen. Bei fehlendem Leergewicht zur Bestandspflege wechseln und danach erneut scannen. |
| Wiegen | Große Bruttoanzeige in Gramm. Darunter Leergewicht und Status „Gewicht stabilisiert sich“ bzw. „Messung bereit“. | Erst bei stabilem Signal einen Vorschlag abrufen |
| Prüfen | Vorgeschlagene Restmenge prominent. Brutto, Leergewicht und die bisherige Restmenge bleiben sichtbar. Zwei große Touchflächen am unteren Rand. | „Restmenge bestätigen“ oder „Verwerfen“ |
| Ergebnis | „Restmenge gespeichert“ nach erfolgreicher Serverantwort oder „Messung verworfen“ nach bestätigtem Verwerfen. | „Nächste Spule“ |
| Fehler | Ursache und konkrete Handlung im selben Bildschirm. Bei unbekanntem Tag „Tag keiner aktiven Spule zugeordnet“, bei Überlast „Gewicht von der Waage nehmen“, bei Verbindungsfehler „Verbindung prüfen“. | Erneut scannen, wiegen oder dieselbe Anfrage wiederholen |

Die Oberfläche verwendet eine Kopfzeile für den Verbindungsstatus, einen zentralen Bereich für Spule und Gewicht und eine feste Fußzeile für Aktionen. Beim Wechsel der Spule wird der bisherige Vorschlag sichtbar abgeschlossen oder bewusst offengelassen. Bei einem Timeout während der Bestätigung bleibt die Messungs-ID für die Wiederaufnahme erhalten. Die Oberfläche zeigt den Erfolg erst nach Rückmeldung des Servers. Die spätere Firmware bestimmt Kalibrierung, Abtastrate und Stabilitätskriterien der Waage.
