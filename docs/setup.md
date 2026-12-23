# Setup

## Voraussetzungen
- Python 3.13
- Supabase CLI (Windows: über Scoop, `scoop bucket add supabase https://github.com/supabase/scoop-bucket.git` und `scoop install supabase`)
- Supabase-Projekt "Fantasie Tschutte", ref `vzlgyhkjsvnujcnnvzqw`, Region eu-central-2
- Sportmonks API-Token

## Lokal starten
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
flask --app app run --debug
```
Dann http://127.0.0.1:5000 öffnen. Die Befehle im Terminal von PyCharm (Alt+F12) oder in PowerShell im Projektordner eingeben.

## Umgebungsvariablen
In `.env` (wird von git ignoriert). Vorlage: `.env.example`.

| Variable | Zweck |
|---|---|
| SUPABASE_URL | URL des Supabase-Projekts |
| SUPABASE_PUBLISHABLE_KEY | Öffentlicher Key für die Web-App, Rechte über Row Level Security |
| SUPABASE_SECRET_KEY | Geheimer Key, nur für den Import-Job, nie im Browser |
| SPORTMONKS_API_TOKEN | Zugriff auf Sportmonks |
| FLASK_SECRET_KEY | Signiert das Session-Cookie (enthält die Supabase-Login-Session) |

## Datenbank und Supabase-Einstellungen
Wir arbeiten direkt auf dem gehosteten Projekt, alles liegt trotzdem im Repo:
- Schema-Änderungen als Migration: `supabase migration new <name>`, SQL schreiben, Vorschau mit `supabase db push --dry-run --remote`, dann `supabase db push --yes --remote`.
- Auth-Einstellungen (Site-URL, Redirect-URLs, E-Mail-Bestätigung) in `supabase/config.jsonc`. Vorschau mit `supabase config diff`, hochladen mit `supabase config push --yes`.
- Neue Tabellen sind für die API nicht automatisch freigegeben: neben der RLS-Policy braucht es ein `grant ... to anon, authenticated`.
- Einmalig pro Rechner: `supabase login`, dann `supabase link --project-ref vzlgyhkjsvnujcnnvzqw`.

## Import-Job Stammdaten
Holt Saison, Vereine, Spieler (mit Position und Geburtsdatum), Spielplan und laufende Verletzungen und Sperren von Sportmonks und schreibt sie per Upsert über die `sportmonks_id` nach Supabase. Ein zweiter Lauf ändert nur, was sich geändert hat. Spieler, die in keinem Kader mehr stehen, werden auf `aktiv = false` gesetzt. Jeder Lauf steht in `import_lauf`.

```
python -m jobs.importieren --trocken             # nur holen und zusammenfassen
python -m jobs.importieren                       # holen und schreiben (braucht SUPABASE_SECRET_KEY)
python -m jobs.importieren --platzhalterpreise   # zusätzlich Testpreise für Spieler ohne Preis
python -m jobs.importieren --aus-cache           # keine API-Calls, nur .cache/sportmonks
```

Sportmonks-Antworten werden 12 Stunden in `.cache/sportmonks/` zwischengespeichert. Ein Lauf ohne Cache braucht rund 27 API-Calls (12 Kader, 12 Vereine mit Ausfällen, Spielplan, Saison).

Die **Platzhalterpreise** (4.0 bis 10.0 Mio., zufällig pro Spieler) sind nur zum Testen. Sobald die echten Preise per CSV kommen, überschreibt der Admin-Upload sie.

In GitHub läuft der Job täglich um 05:00 UTC (`.github/workflows/import-stammdaten.yml`) oder von Hand über «Run workflow». Dafür braucht das Repository die Secrets `SPORTMONKS_API_TOKEN` und `SUPABASE_SECRET_KEY`.

## Deployment
- Web-App: Render, beschrieben in `render.yaml` (Blueprint). Einmalig: Render-Konto anlegen, «New > Blueprint», Repository wählen, `SUPABASE_URL` und `SUPABASE_PUBLISHABLE_KEY` im Render-Dashboard eintragen. `FLASK_SECRET_KEY` erzeugt Render selbst. Jeder Merge auf `main` deployt neu.
- Danach die Render-URL in `supabase/config.jsonc` als Site-URL und Redirect-URL (`<url>/auth/callback`) eintragen und mit `supabase config push` hochladen.
- Der Free-Plan schläft nach 15 Minuten ohne Aufruf ein, der erste Aufruf danach dauert einige Sekunden.
- Import-Job: GitHub Actions mit den Keys als Repository Secrets
