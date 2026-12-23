# Seitenstruktur (Flask)

Entwurf M2 (Systementwurf), nachgeführt am 23.12.2026: alle R1-Seiten sind gebaut, Ligen, `/admin/jobs` und `/admin/korrekturen` kommen mit R2. Baut auf dem Flask-Grundgerüst auf (Blueprints `auth` und `main`, Supabase-Client pro Request). Datenmodell siehe [datenmodell.md](datenmodell.md).

## Code-Aufteilung

Getrennte Module, damit Import und Punkte ohne die Web-App testbar und austauschbar sind (QA-14).

```
app/                    Flask-Web-App
  __init__.py           create_app(), Blueprints registrieren
  supabase_client.py    Client pro Request (Login im Session-Cookie)
  auth.py  main.py  konto.py  team.py  transfers.py  spieler.py
  punkte.py  ranglisten.py  spielplan.py  info.py  admin.py  daten.py (gemeinsame Abfragen)
  templates/            Jinja: base.html, je Blueprint ein Ordner, Ausschnitte für HTMX beginnen mit _
  static/               app.css, app.js (Popups), team.js (Aufstellung), spielfeld.js (Transfers), vendor/ (HTMX, Schrift)
fantasy/                Reine Spiellogik, ohne Flask und ohne Supabase
  regeln.py             Kader-, Formations- und Transferregeln (KAD, AUF, TRA, CHP)
  punkte.py             Punkte pro Spieler, Auto-Wechsel, Captain, Chips (PKT)
jobs/                   Läuft in GitHub Actions
  sportmonks.py         API-Client (einziger Ort, der Sportmonks kennt)
  importieren.py        Stammdaten, Spielplan, Ausfälle
  statistik.py          Sportmonks-Aufgebot in Statistikzeilen umwandeln
  datenbank.py          Verbindung und Protokoll für die Jobs
  auswerten.py          Runde sperren, Punkte rechnen, festschreiben
tests/                  pytest, vor allem für fantasy/ (QA-02)
supabase/migrations/    SQL: Tabellen, RLS, Funktionen, Views
```

## Seiten

Zugriff: **Ö** = öffentlich, **M** = angemeldeter Manager, **A** = Admin. HTMX-Teile sind Ausschnitte, die eine Seite nachlädt, ohne neu zu laden.

### Konto und Einstieg

| URL | Blueprint | Zugriff | Inhalt | Anforderungen |
|---|---|---|---|---|
| `/` | main | Ö / M | Abgemeldet: Kurzvorstellung, Login. Angemeldet: nächste Deadline mit Countdown, eigene Punkte und Rang, Punkte der letzten Runde | INF-01, AUF-06 |
| `/auth/login`, `/auth/signup`, `/auth/callback`, `POST /auth/logout` | auth | Ö | Gibt es schon | BEN-01–03 |
| `/auth/passwort-vergessen`, `/auth/passwort-neu` | auth | Ö | Reset-Mail anfordern, neues Passwort setzen | BEN-04 |
| `/konto` | konto | M | Teamname ändern, Konto löschen (mit Bestätigung) | BEN-05, BEN-06 |
| `/team/erstellen` | team | M | Erster Besuch: Teamname festlegen, dann weiter zu `/transfers` im Modus «Kader erstellen» | BEN-05, KAD-06 |

### Spielen (untere Navigation auf dem Smartphone, UI-19)

| URL | Blueprint | Zugriff | Inhalt | Anforderungen |
|---|---|---|---|---|
| `/team` | team | M | **Mein Team.** Vor der Deadline: Spielfeld mit Startelf, Bank darunter, Gegner (H/A), C/V, Ausfall-Symbol, Formation, Chip-Buttons. Solange eine Runde läuft, führt `/team` zu den Punkten; `?ansicht=aufstellung` zeigt trotzdem die nächste Runde | UI-01, UI-03–09, UI-13, UI-15–18, AUF-01–05 |
| `POST /team/aufstellung` | team | M | Speichert Startelf, Bankreihenfolge, Captain, Vize über `aufstellung_speichern` | AUF-01–05 |
| `POST /team/chip`, `POST /team/chip/entfernen` | team | M | Chip aktivieren bzw. zurücknehmen | CHP-03–06, UI-18 |
| `/transfers` | transfers | M | **Transfers.** Alle 15 Spieler auf dem Spielfeld nach Position, Restbudget, Gratis-Transfers. Im ersten Besuch leeres Feld zum Kader erstellen | UI-02, UI-03, UI-09, UI-13, KAD-01–05, TRA-01 |
| `GET /spieler/tabelle` (HTMX) | spieler | M | Spielerliste für eine Position mit Filtern (Verein, Position, nur bezahlbar) und Sortierung (Preis, Saisonpunkte) | UI-10–12, KAD-01 |
| `POST /transfers/vorschau` (HTMX) | transfers | M | Übersicht: Ab- und Zugänge, Restbudget, übrige Gratis-Transfers, Punkteabzug | UI-14, TRA-03 |
| `POST /transfers/bestaetigen` | transfers | M | Speichert über `kader_speichern` | TRA-01–05 |
| `/ranglisten` | ranglisten | M | Gesamtrangliste aller Manager mit Gesamtpunkten und Punkten der letzten Runde; in R2 dazu die eigenen privaten Ligen. Nur mit Login | LIG-01, LIG-04 |
| `/spielplan`, `/spielplan/<nr>` | spielplan | Ö | Spiele einer Runde mit Anstosszeit (Europe/Zurich), Resultate, Verschiebungen | INF-03 |

### Weitere Seiten

| URL | Blueprint | Zugriff | Inhalt | Anforderungen |
|---|---|---|---|---|
| `/punkte/<nr>` | punkte | M | Eigene Punkte einer Runde, aufgeschlüsselt pro Spieler und Aktion | PKT-08 |
| `/manager/<team_id>/<nr>` | punkte | M | Kader und Punkte eines anderen Managers, erst nach der Deadline | LIG-05, PKT-08 |
| `GET /spieler/<id>` (HTMX) | spieler | Ö | Popup: Preis, Punkte pro Runde, nächste 3 Gegner. Aktionen je nach Seite (Captain/Vize oder Ersetzen) | UI-09, INF-04 |
| `/regeln` | info | Ö | Spielregeln und Punktetabelle (aus `punkteregel`) | INF-02 |
| `/datenschutz`, `/impressum` | info | Ö | Rechtliche Pflichtseiten, Quellenangabe Sportmonks | RB-06, RB-08, RB-09 |

### Ligen (R2)

| URL | Zugriff | Inhalt | Anforderungen |
|---|---|---|---|
| `/ligen/neu` | M | Liga anlegen, Code anzeigen | LIG-02 |
| `/ligen/beitreten` | M | Code eingeben | LIG-03 |
| `/ligen/<id>` | M | Rangliste der Liga, Liga verlassen | LIG-03, LIG-04 |

### Administration

| URL | Zugriff | Inhalt | Anforderungen |
|---|---|---|---|
| `/admin` | A | Übersicht: offene Runde, Spieler ohne Preis, letzte Job-Läufe | ADM-04 (R2) |
| `/admin/preise` | A | CSV hochladen (Spalten `sportmonks_id;preis`), Vorschau, übernehmen; einzelne Preise ändern | ADM-01 |
| `/admin/spieler-ohne-preis` | A | Liste mit Name, Verein, Position, erfasst am, Preis direkt setzen (HTMX) | ADM-05 |
| `/admin/jobs` (R2) | A | Import oder Auswertung einer Runde starten (löst den GitHub-Workflow per `workflow_dispatch` aus), Status der Läufe | ADM-02, ADM-04 |
| `/admin/korrekturen` (R2) | A | Statistik eines Spielers in einem Spiel korrigieren, Protokoll | ADM-03 |

## Navigation

```mermaid
flowchart TD
  S["/ Startseite"] --> T["/team Mein Team"]
  S --> TR["/transfers"]
  S --> R["/ranglisten"]
  S --> SP["/spielplan"]
  T --> P["/punkte/nr"]
  T -.Popup.-> SPI["/spieler/id"]
  TR -.Popup.-> SPI
  TR -.HTMX.-> TL["/spieler/tabelle"]
  R --> MA["/manager/team/nr"]
  R --> L["/ligen (R2)"]
  S --> K["/konto"]
  S --> RE["/regeln"]
```

Auf dem Smartphone ist die untere Leiste fest: Mein Team, Transfers, Spieler, Rangliste, Spielplan. UI-19 nennt vier Punkte ohne «Spieler». Startseite, Konto und Regeln sind über das Logo und ein Menü oben erreichbar.

## Interaktion auf dem Spielfeld

- **Server rendert, JavaScript tauscht.** Flask liefert das Spielfeld fertig als HTML mit den Spielerdaten als `data-`-Attributen. `static/team.js` übernimmt Drag-and-Drop (Pointer Events, Maus und Touch) und Antippen-zum-Tauschen (UI-04–06), hebt gültige Tauschpartner hervor, ordnet die Formation neu und benennt sie (UI-07) und prüft die Regeln für die sofortige Anzeige (UI-13). Gespeichert wird erst per Button.
- **HTMX für Listen und Popups:** Spielerliste, Spieler-Popup und Transfer-Vorschau kommen als HTML-Ausschnitte vom Server.
- **Warnung beim Verlassen** mit `beforeunload`, solange Änderungen ungespeichert sind (UI-16).
- **Regeln an drei Orten, eine Quelle der Wahrheit:** JavaScript nur für die Anzeige, `fantasy/regeln.py` für Fehlermeldungen, Datenbankfunktion als verbindliche Prüfung.

## Offene Fragen

1. **Kader erstellen als eigene Seite?** Vorschlag: nein, dieselbe Seite `/transfers` mit leerem Spielfeld. Weniger Code, gleiche Bedienung.
2. **Ranglisten nur für Angemeldete (entschieden 20.12.2026):** ja, in allen Releases.
3. **Admin-Jobs starten (entschieden 20.12.2026):** In R1 von Hand in GitHub (Actions, «Run workflow» mit Rundennummer). Der Button unter `/admin/jobs` kommt in R2 zusammen mit ADM-04; dafür braucht die App einen GitHub-Token mit Recht auf Workflows.
