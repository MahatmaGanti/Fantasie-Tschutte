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
| SUPABASE_SECRET_KEY | Geheimer Key, nur für die Jobs (Import, Auswertung), nie im Browser |
| SPORTMONKS_API_TOKEN | Zugriff auf Sportmonks |
| FLASK_SECRET_KEY | Signiert das Session-Cookie (enthält die Supabase-Login-Session) |
| IMPRESSUM_NAME, IMPRESSUM_ADRESSE, IMPRESSUM_EMAIL | Betreiber für Impressum und Datenschutz, Adresszeilen mit `;` getrennt. Leer: Hinweis «folgt noch» |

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

Die **Platzhalterpreise** (4.0 bis 10.0 Mio., zufällig pro Spieler) sind nur zum Testen. Echte Preise: in der App unter «Admin > Preise» die Spielerliste herunterladen, die Spalte «Preis» ausfüllen, als CSV speichern und hochladen. Leere Felder werden übersprungen. Mit dem Haken «aus dem Verkauf nehmen» verlieren diese Spieler ihren Preis und sind nicht mehr kaufbar.

In GitHub läuft der Job täglich um 05:00 UTC (`.github/workflows/import-stammdaten.yml`) oder von Hand über «Run workflow». Dafür braucht das Repository die Secrets `SPORTMONKS_API_TOKEN` und `SUPABASE_SECRET_KEY`.

## Auswertungs-Job
Friert die Kader nach der Deadline ein, holt Spielstatistiken, rechnet Punkte und schreibt fertige Runden fest. Ein zweiter Lauf ändert nichts, wenn sich die Daten nicht geändert haben.

```
python -m jobs.auswerten                        # alle offenen Runden
python -m jobs.auswerten --runde 19             # eine Runde neu holen und rechnen, auch wenn sie final ist
python -m jobs.auswerten --runde 19 --nur-punkte  # nur rechnen, z. B. nach geänderten Punkteregeln
python -m jobs.auswerten --schleife             # an Spieltagen alle 15 Minuten, bis alle Spiele fertig sind
```

| Status der Runde | Bedeutung |
|---|---|
| laufend | Deadline vorbei, Spiele offen. Punkte ändern sich noch |
| provisorisch | Alle Spiele gespielt, Korrekturen möglich. Auch solange ein verschobenes Spiel fehlt |
| final | Am Tag nach dem letzten Spiel ab 05:00 Schweizer Zeit festgeschrieben |

In GitHub: «Auswertung» (`auswertung.yml`) läuft an Nachmittagen und Abenden, von Hand mit Rundennummer über «Run workflow». Die Festschreibung macht der tägliche Lauf von «Import Stammdaten». Beide brauchen `SPORTMONKS_API_TOKEN` und `SUPABASE_SECRET_KEY`. GitHub schaltet Zeitpläne in öffentlichen Repositories ab, wenn 60 Tage nichts passiert; dann unter Actions wieder einschalten.

## Tests
```
pip install -r requirements-dev.txt
pytest                                          # Logik, ohne Datenbank
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres POSTGREST_BIN=/pfad/postgrest pytest
```
Mit Postgres kommen die Datenbank-Tests dazu, mit [PostgREST](https://github.com/PostgREST/postgrest/releases) auch Seiten und Jobs. In GitHub läuft alles bei jedem Pull Request (`tests.yml`). `TEST_DATABASE_URL` nie auf das echte Projekt zeigen lassen.

## Deployment
- Web-App: Render, beschrieben in `render.yaml` (Blueprint). Einmalig: Render-Konto anlegen, «New > Blueprint», Repository wählen, `SUPABASE_URL` und `SUPABASE_PUBLISHABLE_KEY` im Render-Dashboard eintragen. `FLASK_SECRET_KEY` erzeugt Render selbst. Jeder Merge auf `main` deployt neu, sobald die Tests grün sind. Optional die drei `IMPRESSUM_`-Werte eintragen, vor einem öffentlichen Start nötig.
- Danach die Render-URL in `supabase/config.jsonc` als Site-URL und Redirect-URL (`<url>/auth/callback`) eintragen und mit `supabase config push` hochladen.
- Der Free-Plan schläft nach 15 Minuten ohne Aufruf ein, der erste Aufruf danach dauert einige Sekunden.
- Jobs: GitHub Actions mit den Keys als Repository Secrets
