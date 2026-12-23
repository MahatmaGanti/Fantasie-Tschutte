# Fantasie Tschutte
Fantasy-Fussball für die Swiss Super League: Kader mit 100 Mio. zusammenstellen, aufstellen, Punkte aus echten Spielen sammeln.

Flask und Jinja für die Web-App, Supabase (Postgres) für Daten, Login und Regeln, GitHub Actions für Import und Punkte, Sportmonks als Datenquelle.

| Ordner | Inhalt |
|---|---|
| `app/` | Web-App (Seiten, Templates, CSS, JavaScript) |
| `fantasy/` | Spiellogik ohne Datenbank: Regeln, Punkte, Zeit |
| `jobs/` | Import der Stammdaten und Auswertung der Runden |
| `supabase/` | Migrationen und Einstellungen |
| `tests/` | Tests für Logik, Datenbank, Jobs und Seiten |

Loslegen: [docs/setup.md](docs/setup.md). Übersicht der Doku: [docs/README.md](docs/README.md).
