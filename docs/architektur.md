# Architektur

## Überblick

```mermaid
flowchart LR
    U[Browser] -->|HTML/HTMX| F[Flask-App]
    F -->|supabase-py| S[(Supabase Postgres, EU)]
    F --> A[Supabase Auth]
    G[GitHub Actions, zeitgesteuert] -->|Import und Punkte| S
    G -->|REST API| M[Sportmonks]
```

## Bausteine
- **Web-App:** Flask mit Jinja-Templates und HTMX für interaktive Teile, ohne eigenes JavaScript-Framework
- **Datenbank und Login:** Supabase (Postgres und Auth), Region EU, Zugriff über supabase-py
- **Import und Punkte:** Python-Skript, das per GitHub Actions nach Zeitplan läuft. Holt Daten von Sportmonks, schreibt sie in Supabase und berechnet die Punkte
- **Hosting Flask:** [offen] Render oder Railway

## Grundsätze
- Nur Python als Sprache
- Punkteberechnung als eigenes Modul, damit sie gut testbar ist
- Geheimnisse (API-Keys) nur in Umgebungsvariablen bzw. GitHub Secrets

## Offen
- Row Level Security: Entwurf in [datenmodell.md](datenmodell.md#row-level-security)
- Seiten und Module: Entwurf in [seitenstruktur.md](seitenstruktur.md)
- Live-Punkte während der Spiele alle 15 Minuten (entschieden 20.12.2026). Weil geplante GitHub-Workflows oft verspätet starten, startet pro Anstoss-Zeitfenster ein Lauf kurz vor Anpfiff und fragt danach selbst alle 15 Minuten ab, bis alle Spiele beendet sind. Stammdaten, Spielplan und Ausfälle täglich.
