# Datenquelle Sportmonks

## Benötigte Daten
- Clubs der Super League
- Spieler mit Position und Club
- Spielplan mit Runden und Anspielzeiten
- Resultate und Spielereignisse (Tore, Assists, Karten, Wechsel)
- Spielerstatistiken pro Spiel (Minuten, Paraden, Gegentore)

## Offene Fragen
- [offen] Welcher Plan deckt die Super League ab und was kostet er?
- [offen] Sind Assists und Paraden im gewählten Plan enthalten?
- [offen] Wie schnell sind Daten nach Spielende verfügbar?
- [offen] Rate-Limits der API
- [offen] Nutzungsbedingungen: Darf man die Daten in einer öffentlichen App zeigen?

## Import-Ablauf (Entwurf)
1. Stammdaten (Clubs, Spieler, Spielplan) zu Saisonbeginn und dann wöchentlich aktualisieren
2. Nach jedem Spieltag Statistiken holen
3. Punkte berechnen und in Supabase speichern

## Zuordnung
Sportmonks-IDs werden in eigenen Feldern (`sportmonks_id`) gespeichert, damit Updates eindeutig zugeordnet werden.
