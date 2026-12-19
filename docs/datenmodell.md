# Datenmodell

Erster Entwurf. Namen und Felder sind noch [offen].

```mermaid
erDiagram
    CLUB ||--o{ SPIELER : hat
    SPIELRUNDE ||--o{ SPIEL : enthaelt
    CLUB ||--o{ SPIEL : "spielt (heim/gast)"
    SPIEL ||--o{ SPIELER_STATISTIK : liefert
    SPIELER ||--o{ SPIELER_STATISTIK : hat
    BENUTZER ||--|| TEAM : besitzt
    TEAM ||--o{ KADER_EINTRAG : hat
    SPIELER ||--o{ KADER_EINTRAG : "ist in"
    TEAM ||--o{ TRANSFER : macht
    TEAM ||--o{ TEAM_PUNKTE : erzielt
    SPIELRUNDE ||--o{ TEAM_PUNKTE : "gilt für"
```

## Tabellen

| Tabelle | Zweck | Wichtige Felder |
|---|---|---|
| club | Super-League-Clubs | id, name, kuerzel, sportmonks_id |
| spieler | Spieler mit Position und Preis | id, club_id, name, position, preis, sportmonks_id |
| spielrunde | Runde mit Deadline | id, nummer, deadline, abgeschlossen |
| spiel | Einzelnes Spiel | id, spielrunde_id, heim_club_id, gast_club_id, anpfiff, sportmonks_id |
| spieler_statistik | Leistung pro Spiel | spiel_id, spieler_id, minuten, tore, assists, karten, punkte |
| benutzer | kommt aus Supabase Auth | id, anzeigename |
| team | Fantasy-Team eines Benutzers | id, benutzer_id, name, budget_rest |
| kader_eintrag | Spieler im Team pro Runde | team_id, spielrunde_id, spieler_id, in_startelf, ist_captain, ist_vize |
| transfer | Ein- und Verkäufe | team_id, spielrunde_id, spieler_raus_id, spieler_rein_id, kosten |
| team_punkte | Punkte pro Runde | team_id, spielrunde_id, punkte, abzug |

[offen] Kader pro Runde speichern oder nur Änderungen? Pro Runde ist einfacher für die Punkteberechnung.
