# Entscheide

Kurze Notizen zu wichtigen Entscheiden. Neue Einträge oben anfügen.

## 2026-12-20 Systementwurf M2
- Spielregeln (Kader, Aufstellung, Chips, Deadline) verbindlich in SQL-Funktionen, Punkteberechnung in Python. Grund: Mit dem eigenen Login könnte ein Manager Flask umgehen.
- Vereinswechsel wie FPL: Spieler bleibt im Kader und zählt beim neuen Verein; vorübergehend 4 pro Verein möglich, aber kein weiterer Kauf dieses Vereins.
- Deadline richtet sich nach dem ersten Spiel, das noch in der Runde stattfindet.
- Teamnamen eindeutig. Ranglisten nur mit Login, in allen Releases. Keine öffentlichen Ligen, nur Gesamtrangliste und private Ligen.
- Admin-Jobs in R1 von Hand in GitHub, Button in der App mit ADM-04 in R2.
- Live-Punkte alle 15 Minuten.

## 2026-12-19 Projektname «Fantasie Tschutte»
«Super League» ist eine Marke der Swiss Football League, darum ein eigener Name.

## 2026-12-19 Supabase als Backend
Supabase (Free Plan zum Start, Region EU) für Datenbank und Login. Bekannt von der Arbeit, wenig Betriebsaufwand.

## 2026-12-19 Python-Stack mit Flask
Flask mit Jinja und HTMX, weil Python die einzige bekannte Sprache ist. Kein separates Frontend-Framework.

## 2026-12-19 Plattform Web
Nur Web-App, keine native Mobile-App im MVP.

## 2026-12-20 Hosting auf Render
Die Web-App läuft auf Render (Gratis-Plan zum Start). Der Gratis-Plan schläft nach Leerlauf ein, der erste Aufruf dauert dann länger; ab etwa 7 USD pro Monat läuft sie durchgehend. Alternative war Railway, dort gibt es nur ein einmaliges Startguthaben und danach Abrechnung nach Verbrauch. Konfiguration in `render.yaml`.

## 2026-12-20 Zeit und Format zentral
Zeitzone Europe/Zurich und die Formate (TT.MM.JJJJ) liegen in `fantasy/zeit.py`. Gespeichert wird in UTC.

## Vorlage
```
## JJJJ-MM-TT Titel
Was wurde entschieden und warum. Welche Alternativen gab es.
```
