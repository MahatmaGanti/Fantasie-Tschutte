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
- [offen] Row Level Security in Supabase: welche Regeln
- [offen] Wie oft läuft der Import (täglich, nach jedem Spieltag, live)?
