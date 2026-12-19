# Setup

Noch kein Code vorhanden. Diese Seite wird ergänzt, sobald die App startet.

## Voraussetzungen
- Python [offen] Version, z. B. 3.12
- Supabase-Projekt (Region EU)
- Sportmonks API-Key

## Lokal starten (geplant)
```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
flask --app app run --debug
```

## Umgebungsvariablen
In einer `.env`-Datei, die nicht ins Repo kommt.

| Variable | Zweck |
|---|---|
| SUPABASE_URL | URL des Supabase-Projekts |
| SUPABASE_KEY | API-Key (anon für die App, service_role nur für den Import) |
| SPORTMONKS_API_KEY | Zugriff auf Sportmonks |
| FLASK_SECRET_KEY | Session-Schlüssel für Flask |

## Deployment
- Web-App: [offen] Render oder Railway
- Import-Job: GitHub Actions mit den Keys als Repository Secrets
