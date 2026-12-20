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

## Deployment
- Web-App: [offen] Render oder Railway. Dann Site-URL und Redirect-URL in `supabase/config.jsonc` ergänzen.
- Import-Job: GitHub Actions mit den Keys als Repository Secrets
