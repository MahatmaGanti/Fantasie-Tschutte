# Datenmodell

Entwurf M2 (Systementwurf), Stand 20.12.2026. Grundlage: [Anforderungen](https://app.notion.com/p/43bfdaade352815b9dabd5b02d221e9c) (R1 zuerst), [Spielregeln](https://app.notion.com/p/43bfdaade35281a59067ea7b8db0d86c) und das BPMN-Diagramm «Ablauf einer Spielrunde» (v2).

Umgesetzt als Migrationen in `supabase/migrations/2026122013*.sql`, am 20.12.2026 auf Supabase angewendet. `20261223140000_konto_und_transfers.sql` kommt mit `supabase db push` dazu. Offene Fragen stehen am Schluss.

## Grundideen

1. **Stammdaten kommen vom Import, Spielstände vom Manager.** Vereine, Spieler, Runden, Spiele und Statistiken schreibt nur der Import-Job (GitHub Actions mit dem Secret Key). Teams, Kader und Ligen schreiben die Manager über die Web-App, mit ihren eigenen Rechten (RLS).
2. **Ein Kader pro Team und Spielrunde (Snapshot).** Für jede Runde gibt es 15 Zeilen in `kader_eintrag`. Vor der Deadline bearbeitet der Manager die Zeilen der nächsten Runde, danach sind sie eingefroren. Das macht Punkteberechnung, «Aufstellung der Vorrunde übernehmen» (AUF-07), verschobene Spiele (PKT-07) und Free Hit (CHP-05) einfach: Nach einem Free Hit wird die Runde davor kopiert statt der Free-Hit-Runde.
3. **Die Deadline prüft die Datenbank selbst.** Jede Änderung vergleicht `now()` mit `spielrunde.deadline`. Damit ist AUF-05 auch dann erfüllt, wenn der Job zur Deadline nicht genau läuft.
4. **Live-Punkte offen halten.** Statistiken haben einen `stand` (live, provisorisch, final). Wie oft der Job live rechnet (entschieden: alle 15 Minuten), ändert nur den Zeitplan des Jobs, nicht die Tabellen. Fehlt ein Wert live (z. B. Paraden), bleibt er `null` und die Punkte sind provisorisch (PKT-05).
5. **Abgeleitetes nicht doppelt speichern.** Restbudget, Kaderwert, Altersschnitt und Ranglisten sind Views. Gespeichert werden nur Werte, die der Job für die Nachvollziehbarkeit festschreibt (Punkte pro Runde).

## ER-Diagramm

```mermaid
erDiagram
    SAISON ||--o{ SPIELRUNDE : hat
    SPIELRUNDE ||--o{ SPIEL : "enthält (ursprüngliche Runde)"
    VEREIN ||--o{ SPIEL : "heim / gast"
    VEREIN ||--o{ SPIELER : hat
    SPIELER ||--o{ SPIELER_AUSFALL : hat
    SPIEL ||--o{ SPIELER_STATISTIK : liefert
    SPIELER ||--o{ SPIELER_STATISTIK : hat

    AUTH_USERS ||--o| TEAM : besitzt
    TEAM ||--o{ TEAM_RUNDE : "pro Runde"
    SPIELRUNDE ||--o{ TEAM_RUNDE : "gilt für"
    TEAM_RUNDE ||--|{ KADER_EINTRAG : "15 Spieler"
    SPIELER ||--o{ KADER_EINTRAG : "ist in"
    TEAM ||--o{ TRANSFER : macht
    SPIELRUNDE ||--o{ TRANSFER : "vor Deadline von"
    TEAM ||--o{ CHIP_EINSATZ : setzt
    SPIELRUNDE ||--o{ CHIP_EINSATZ : "in"

    TEAM ||--o{ LIGA_MITGLIED : "ist in"
    LIGA ||--o{ LIGA_MITGLIED : hat

    SAISON {
        int id PK
        text name "2026/27"
        bigint sportmonks_id UK
        bool aktiv
    }
    SPIELRUNDE {
        int id PK
        int saison_id FK
        int nummer "1 bis 38"
        int chip_haelfte "1 = Runde 1-33, 2 = ab 34"
        timestamptz deadline
        text status "geplant, offen, laufend, provisorisch, final"
    }
    VEREIN {
        int id PK
        bigint sportmonks_id UK
        text name
        text kuerzel
    }
    SPIEL {
        int id PK
        bigint sportmonks_id UK
        int spielrunde_id FK
        int heim_verein_id FK
        int gast_verein_id FK
        timestamptz anpfiff
        text status "geplant, live, beendet, verschoben, abgesagt"
        int tore_heim
        int tore_gast
    }
    SPIELER {
        int id PK
        bigint sportmonks_id UK
        int verein_id FK
        text anzeigename
        text position "TH, VE, MF, ST"
        date geburtsdatum
        numeric preis "null = nicht kaufbar"
        bool aktiv
    }
    SPIELER_AUSFALL {
        int id PK
        int spieler_id FK
        text typ "verletzung, sperre"
        date von
        date bis
    }
    SPIELER_STATISTIK {
        int spiel_id PK, FK
        int spieler_id PK, FK
        int minuten
        int tore
        int assists
        text stand "live, provisorisch, final"
        int punkte
        jsonb punkte_detail
    }
    TEAM {
        uuid id PK "= auth.users.id"
        text name UK
        int erste_runde_id FK
    }
    TEAM_RUNDE {
        uuid team_id PK, FK
        int spielrunde_id PK, FK
        int gratis_transfers
        int transfers_bezahlt
        int punkte
        bool provisorisch
    }
    KADER_EINTRAG {
        uuid team_id PK, FK
        int spielrunde_id PK, FK
        int platz PK "1-11 Startelf, 12-15 Bank"
        int spieler_id FK
        numeric kaufpreis
        bool ist_captain
        bool ist_vize
        int faktor "0, 1, 2, 3"
        int punkte
    }
    TRANSFER {
        int id PK
        uuid team_id FK
        int spielrunde_id FK
        int spieler_raus_id FK
        int spieler_rein_id FK
        bool kostenlos
    }
    CHIP_EINSATZ {
        uuid team_id PK, FK
        text chip PK
        int haelfte PK
        int spielrunde_id FK
    }
    LIGA {
        int id PK
        text name
        text code UK
        uuid erstellt_von FK
    }
    LIGA_MITGLIED {
        int liga_id PK, FK
        uuid team_id PK, FK
    }
```

Nicht im Diagramm, weil ohne Beziehung zum Spiel: `punkteregel`, `import_lauf`, `admin_korrektur` (siehe unten).

## Tabellen

Namen deutsch, ohne Umlaute, Einzahl, snake_case. IDs der Stammdaten sind `int generated always as identity`, dazu `sportmonks_id` als eindeutiger Schlüssel für den Abgleich (DAT-06, idempotent per `upsert on conflict (sportmonks_id)`). Alle Zeitpunkte als `timestamptz` (UTC gespeichert, Anzeige in Europe/Zurich, RB-12).

### Stammdaten (schreibt der Import-Job)

| Tabelle | Felder | Schlüssel und Regeln | Anforderungen |
|---|---|---|---|
| `saison` | id, name, sportmonks_id, aktiv | Nur eine Saison mit `aktiv = true` (partieller Unique-Index) | DAT-07 |
| `spielrunde` | id, saison_id, nummer, chip_haelfte, deadline, status, final_am | UK (saison_id, nummer). `chip_haelfte` = 1 für Runde 1–33, 2 ab 34 | AUF-06, CHP-01/02, PKT-04, DAT-07 |
| `verein` | id, sportmonks_id, name, kuerzel | UK sportmonks_id. Keine offiziellen Logos (RB-07) | DAT-01 |
| `spiel` | id, sportmonks_id, spielrunde_id, heim_verein_id, gast_verein_id, anpfiff, status, tore_heim, tore_gast | `spielrunde_id` bleibt die ursprüngliche Runde, auch wenn das Spiel verschoben wird. `anpfiff` wird beim täglichen Abgleich nachgeführt | DAT-02, PKT-07, INF-03, UI-03 |
| `spieler` | id, sportmonks_id, verein_id, vorname, nachname, anzeigename, position, geburtsdatum, preis, aktiv, erfasst_am | `position` als Enum (TH, VE, MF, ST). `preis numeric(4,1)` mit Check `preis >= 3.5`, `null` = nicht kaufbar. `aktiv = false` statt löschen, wenn der Spieler die Liga verlässt | DAT-01, DAT-04, DAT-08, KAD-07/08, ADM-01/05 |
| `spieler_ausfall` | id, spieler_id, typ, grund, von, bis, sportmonks_id | Laufend = `von <= heute` und (`bis` null oder `>= heute`) | DAT-09, UI-17 |
| `spieler_statistik` | spiel_id, spieler_id, verein_id, minuten, tore, assists, paraden, penalty_gehalten, penalty_verschossen, gegentore, gelb, rot, eigentore, stand, punkte, punkte_detail, aktualisiert_am, korrigiert | PK (spiel_id, spieler_id). Werte, die live fehlen, sind `null`. `punkte_detail` z. B. `{"minuten": 2, "tor": 5, "gelb": -1}` für die Aufschlüsselung. `korrigiert = true` schützt Admin-Korrekturen vor dem Überschreiben durch den Import | DAT-03, PKT-01, PKT-05/06, PKT-08, ADM-03 |
| `punkteregel` | aktion, position, punkte, pro_anzahl | PK (aktion, position). `pro_anzahl` für «je 3 Paraden» (3) und «je 2 Gegentore» (2). Startwerte aus Spielregeln Abschnitt 7 | PKT-03 |

### Spielstand der Manager

| Tabelle | Felder | Schlüssel und Regeln | Anforderungen |
|---|---|---|---|
| `team` | id, name, erste_runde_id, erstellt_am | `id` = `auth.users.id`, `on delete cascade`: Löscht ein Manager sein Konto, verschwinden alle seine Daten mit (BEN-06). Name eindeutig, 3–30 Zeichen | BEN-05, BEN-06, KAD-06 |
| `team_runde` | team_id, spielrunde_id, gratis_transfers, transfers_total, transfers_bezahlt, transfer_abzug, punkte_brutto, punkte, provisorisch, berechnet_am | PK (team_id, spielrunde_id). Eine Zeile pro Team und Runde, in der das Team mitspielt | TRA-02/03, PKT-02, PKT-04, LIG-01 |
| `kader_eintrag` | team_id, spielrunde_id, platz, spieler_id, kaufpreis, ist_captain, ist_vize, faktor, punkte | PK (team_id, spielrunde_id, spieler_id), UK (team_id, spielrunde_id, platz), aufgeschoben geprüft, damit Plätze getauscht werden können. Platz 1–11 = Startelf, 12–15 = Bank in Wechselreihenfolge. FK (team_id, spielrunde_id) auf `team_runde`. `punkte` sind die Rohpunkte des Spielers in der Runde, `faktor` (0 bis 3) kommt aus Auto-Wechsel, Captain und Chip. Gezählt wird `punkte × faktor` | KAD-02–04, AUF-01–03, AUF-07–09, TRA-05, UI-15 |
| `transfer` | id, team_id, spielrunde_id, spieler_raus_id, spieler_rein_id, preis_raus, preis_rein, kostenlos, erstellt_am | Ein Transfer gilt für die Runde, vor deren Deadline er gemacht wurde. `kostenlos` bei Wildcard, Free Hit und vor der ersten Deadline | TRA-01–05, TRA-06 (R3) |
| `chip_einsatz` | team_id, chip, haelfte, spielrunde_id, erstellt_am | PK (team_id, chip, haelfte): jeder Chip einmal pro Hälfte. UK (team_id, spielrunde_id): max. 1 Chip pro Runde. `chip` als Enum (wildcard, free_hit, triple_captain, bench_boost). Löschen bis zur Deadline erlaubt (CHP-06) | CHP-01–06, UI-18 |
| `liga` (R2) | id, name, code, erstellt_von, erstellt_am | Code eindeutig, 6 Zeichen, zufällig | LIG-02 |
| `liga_mitglied` (R2) | liga_id, team_id, beigetreten_am | PK (liga_id, team_id) | LIG-03 |

### Betrieb

| Tabelle | Felder | Zweck | Anforderungen |
|---|---|---|---|
| `import_lauf` | id, typ, gestartet_am, beendet_am, status, meldung, details | Protokoll jedes Job-Laufs | DAT-05, ADM-04 |
| `admin_korrektur` (R2) | id, spiel_id, spieler_id, feld, alt, neu, admin_id, erstellt_am | Nachvollziehbare manuelle Korrekturen | ADM-03 |

### Views

Alle Views mit `security_invoker = true`, damit RLS der Grundtabellen gilt.

| View | Inhalt | Anforderungen |
|---|---|---|
| `v_spieler_liste` | Spieler mit Verein, Position, Preis, Saisonpunkten, laufendem Ausfall, nächstem Gegner (H/A) | KAD-01, UI-03, UI-10–12, UI-17 |
| `v_team_budget` | Kaderwert (Summe `kaufpreis`) und Restbudget (100 Mio. minus Kaderwert) der offenen Runde | KAD-04, UI-14 |
| `v_rangliste_gesamt` | Alle Manager (nur mit Login sichtbar): Gesamtpunkte, Punkte letzte Runde, Kaderwert, Altersschnitt, Rang mit Tie-Break | LIG-01, LIG-04 |
| `v_rangliste_liga` (R2) | Wie oben, gefiltert auf Mitglieder einer Liga | LIG-04 |
| `v_offene_runde` | Die nächste Runde mit Deadline in der Zukunft | INF-01, AUF-06 |

## Wie eine Runde durch die Tabellen läuft

Das folgt dem BPMN-Diagramm «Ablauf einer Spielrunde» v2.

1. **Vor der Deadline (Runde N offen):** Der Manager ändert `kader_eintrag`, `transfer` und `chip_einsatz` mit `spielrunde_id = N`. Jede Änderung läuft über eine Datenbankfunktion (siehe RLS), die Regeln und Deadline prüft.
2. **Deadline erreicht:** Ab `now() >= deadline` lehnt die Datenbank jede Änderung für Runde N ab. Der nächste Job-Lauf setzt `status = laufend` und legt für Runde N+1 die `team_runde`- und `kader_eintrag`-Zeilen als Kopie an (nach einem Free Hit die Kopie von Runde N-1). Dabei schreibt er die Gratis-Transfers gut: `min(5, übrige + 1)`.
3. **Während der Spiele:** Der Job schreibt `spieler_statistik` mit `stand = live` und berechnet daraus provisorische Punkte. Ob Sportmonks alle Werte wirklich live liefert, zeigt erst der erste Spieltag nach der Winterpause (siehe [sportmonks.md](sportmonks.md)); fehlende Werte bleiben `null`. Intervall: alle 15 Minuten (entschieden 20.12.2026).
4. **Nach Spielende:** finale Statistiken, Auto-Wechsel (AUF-08), Captain/Vize (AUF-09), Chip-Wirkung, Transferabzug. Ergebnis in `kader_eintrag.faktor/punkte` und `team_runde.punkte`.
5. **Morgen nach dem letzten Spiel:** `status = final`, `final_am` gesetzt (PKT-04). Hat die Runde ein verschobenes Spiel, bleibt sie `provisorisch`, bis auch das Nachholspiel final ist. Gerechnet wird immer mit dem eingefrorenen Kader der ursprünglichen Runde (PKT-07).

## Row Level Security

Grundsatz: RLS auf allen Tabellen im Schema `public`. Die Web-App arbeitet mit dem Publishable Key und dem Login des Managers, der Import-Job mit dem Secret Key (umgeht RLS). Admin wird über `app_metadata.rolle = 'admin'` im Supabase-Login erkannt. Das kann nur der Service-Zugang setzen, nicht der Manager selbst (BEN-07).

```sql
create function ist_admin() returns boolean language sql stable as $$
  select coalesce(auth.jwt() -> 'app_metadata' ->> 'rolle', '') = 'admin'
$$;
```

| Tabelle | Lesen | Schreiben |
|---|---|---|
| Stammdaten (`saison`, `spielrunde`, `verein`, `spiel`, `spieler`, `spieler_ausfall`, `spieler_statistik`, `punkteregel`) | Alle, auch nicht angemeldet (Spielplan und Regeln sind öffentlich) | Nur Import-Job. Admin zusätzlich: `spieler.preis` (ADM-01), `spieler_statistik` (ADM-03), `punkteregel` |
| `team` | Alle Angemeldeten (für Ranglisten; Ranglisten gibt es nie ohne Login, entschieden 20.12.2026) | Eigene Zeile: anlegen mit `id = auth.uid()`, Name ändern |
| `kader_eintrag`, `team_runde`, `chip_einsatz`, `transfer` | Eigene immer. Fremde erst, wenn die Deadline der Runde vorbei ist (LIG-05) | Keine direkten Schreibrechte. Nur über Datenbankfunktionen, siehe unten |
| `liga` (R2) | Mitglieder der Liga | Anlegen für Angemeldete; Beitritt per Code über Funktion |
| `liga_mitglied` (R2) | Mitglieder derselben Liga | Eigene Zeile löschen (Liga verlassen) |
| `import_lauf`, `admin_korrektur` | Nur Admin | Nur Import-Job bzw. Admin |

Beispiel für die Lese-Regel mit Deadline:

```sql
create policy "Eigener Kader oder Deadline vorbei"
  on kader_eintrag for select to authenticated
  using (
    team_id = auth.uid()
    or exists (select 1 from spielrunde r
               where r.id = kader_eintrag.spielrunde_id and r.deadline <= now())
  );
```

### Schreiben über Datenbankfunktionen

Ein Transfer ändert mehrere Tabellen auf einmal (`kader_eintrag`, `transfer`, `team_runde`). Über die REST-Schnittstelle von Supabase geht das nicht in einer Transaktion. Darum schreibt die Web-App über drei Postgres-Funktionen (`security definer`, Aufruf per `supabase.rpc(...)`), die alles in einer Transaktion prüfen und speichern:

| Funktion | Prüft | Anforderungen |
|---|---|---|
| `kader_speichern(runde, spieler[])` | Deadline, 15 Spieler, 2/5/5/3, max. 3 pro Verein, Budget, nur Spieler mit Preis und `aktiv`. Schreibt Transfers und Abzug | KAD-02–05, KAD-08, TRA-01–05 |
| `aufstellung_speichern(runde, plaetze[], captain, vize)` | Deadline, Formation (1 TH, mind. 3 VE, mind. 1 ST), Captain und Vize in der Startelf | AUF-01–05 |
| `chip_setzen(runde, chip)` / `chip_entfernen(runde)` | Deadline, Chip noch verfügbar, max. 1 pro Runde, Wildcard nicht zurücknehmbar nach Transfers | CHP-03–06 |

`konto_loeschen()` löscht das eigene Login; Team, Kader und Punkte verschwinden über `on delete cascade` mit (BEN-06).

Dazu kommen `liga_erstellen(name)` und `liga_beitreten(code)` für private Ligen sowie für den Job `runde_vorbereiten_alle(runde)`: Nach einer Deadline legt sie für alle Teams die nächste Runde an (Kopie des Kaders, Gratis-Transfer gutschreiben). Dieselbe Logik läuft auch beim ersten Speichern in einer neuen Runde, falls der Job noch nicht gelaufen ist.

Gratis-Transfers: In der ersten Runde eines Teams sind alle Transfers gratis, danach gibt es pro Runde 1 dazu, höchstens 5. Transfers unter Wildcard oder Free Hit verbrauchen keine. Wird ein Spieler in derselben Runde gekauft und wieder verkauft, zählt das als ein Transfer; ein Rückkauf hebt den Transfer auf. Ketten werden zusammengefasst: A → X und X → Y zählen als A → Y.

Die gleichen Regeln stehen zusätzlich im Python-Modul `fantasy/regeln.py`, damit die App klare Fehlermeldungen zeigen kann (KAD-05). Die Datenbank ist die letzte Sicherung (QA-12).

## Tests

`tests/db/` prüft Regeln und RLS mit pytest gegen ein lokales Postgres, in dem `tests/db/supabase_stub.sql` die Supabase-Rollen und `auth.uid()` nachbildet. `tests/db/test_app.py` prüft dazu Seiten und Jobs von Anfang bis Ende: `tests/lokal/supabase_lokal.py` startet PostgREST mit einem nachgebauten Login. Die GitHub Action «Tests» führt alles bei jedem PR aus. Lokal:

```
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest tests/db
```

## Offene Fragen

1. **Regeln in der Datenbank (entschieden 20.12.2026):** Die drei Funktionen oben sind in SQL (PL/pgSQL), die Punkteberechnung bleibt Python. Grund: Mit dem eigenen Login könnte ein Manager Flask umgehen und die Datenbank direkt ansprechen (QA-12).
2. **Live-Punkte (entschieden 20.12.2026):** alle 15 Minuten. Das Modell hängt nicht vom Intervall ab, ein Wechsel auf 5 Minuten wäre später nur eine Änderung am Job.
3. **Deadline bei verschobenem erstem Spiel (entschieden 20.12.2026):** Die Deadline richtet sich nach dem ersten Spiel, das noch in der Runde stattfindet. Wird das erste Spiel kurzfristig verschoben, bleibt eine bereits abgelaufene Deadline gültig.
4. **Spieler wechselt den Verein innerhalb der Liga (entschieden 20.12.2026, wie FPL):** Er bleibt im Kader und zählt ab sofort beim neuen Verein. Dadurch können vorübergehend 4 Spieler eines Vereins im Kader sein. `kader_speichern` lehnt dann nur Käufe ab, die einen Verein über 3 bringen oder einen Verein mit schon über 3 Spielern weiter erhöhen; bestehende Spieler müssen nicht verkauft werden.
5. **Ab Runde 34:** Meister- und Abstiegsrunde laufen in derselben Spielrunde (gleiche `nummer`). Vorschlag: keine eigene Tabelle dafür, nur `chip_haelfte = 2`. Format 2026/27 noch prüfen (DAT-07).
6. **Teamname eindeutig (entschieden 20.12.2026):** ja, damit Ranglisten klar sind.
