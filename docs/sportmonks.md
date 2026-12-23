# Sportmonks: Daten für die Super League

Stand 20.12.2026, geprüft mit `scripts/sportmonks_probe.py` an 65 beendeten Spielen der Saison 2026/27
(Runden ab Mitte September, plus Sion–Basel vom 13.12. mit allen Includes).

## Abo und Limits

- Plan: **Starter (Trial bis 2.1.2027)**, enthalten sind Super League (id 591) und Super League Play-offs (id 1681).
- Rate-Limit: **2000 Calls pro Stunde und Entity** (Fixture, League, Player usw. getrennt gezählt), nicht 3000 pro Monat.
  Jede Seite einer paginierten Antwort zählt als ein Call. Bei Überschreitung kommt HTTP 429.
- Saison 2026/27: id 28121. Zeiträume bei `fixtures/between` maximal 100 Tage.

## Felder für die Fantasy-Punkte

Alles kommt aus `fixtures/{id}?include=lineups.details.type;events.type;...` und war in allen 65 beendeten Spielen vorhanden.

| Regel | Sportmonks-Feld (lineups.details) | Gegenprobe |
| --- | --- | --- |
| Minuten (bis/ab 60) | `MINUTES_PLAYED` | Wechsel-Events |
| Tor | `GOALS` | Events `GOAL` + `PENALTY` (0 Abweichungen) |
| Assist | `ASSISTS` | Event `related_player_id` |
| Zu-null, Gegentore | `GOALS_CONCEDED` | Spielstand + Minuten |
| Paraden | `SAVES` | – |
| Penalty gehalten | `PENALTIES_SAVED` | – |
| Penalty verschossen | `PENALTIES_MISSES` | Event `MISSED_PENALTY` |
| Gelb / Rot | `YELLOWCARDS`, `REDCARDS`, `YELLOWRED_CARDS` | Events |
| Eigentor | `OWN_GOALS` | Event `OWNGOAL` |
| Position | `lineups.position` (GOALKEEPER usw.) | – |

Nachgeprüft am 23.12.2026 an denselben 65 Spielen (2016 Einsätze) gegen die Events:

- `GOALS_CONCEDED` zählt nur Gegentore, während der Spieler auf dem Platz stand.
- Bei Gelb-Rot steht je 1 in `YELLOWCARDS` und `YELLOWRED_CARDS`. `jobs/statistik.py` macht daraus eine rote Karte.
- Tore, Assists, Minuten und Gegentore stimmen überall. Bei 4 Einsätzen weicht die Zahl der gelben Karten von den Events ab.
- Manche Werte sind keine Zahlen (z. B. Objekte bei Zusatzfeldern) und werden ignoriert.

## Spieler in mehreren Kadern

Wechselt ein Spieler während der Saison innerhalb der Liga, führt Sportmonks ihn unter **einer** ID in beiden Kadern
(`squads/seasons/.../teams/...`). Am 23.12.2026 waren das Konietzke, Ajeti und Von Moos. Der Import nimmt den neusten
Kadereintrag (höchste `id`). Stand der Spieler dort schon im Aufgebot, gilt der Verein des letzten Aufgebots.

## Verletzungen und Sperren

`include=sidelined.sideline` am Fixture (oder am Team/Spieler) liefert `category` (`injury`, `suspended`),
`start_date`, `end_date`, `games_missed`, `completed`.

## Live

Im Winter nicht live testbar. Laut Sportmonks-FAQ: Spielstand alle 10 bis 30 Sekunden, Events und
Statistiken alle 30 bis 60 Sekunden, endgültige Statistiken etwa 10 Minuten nach Schluss, Korrekturen bis
einige Tage danach. Keine Webhooks, also Polling. Ob die Spielerstatistik für die Super League wirklich live
befüllt wird, zeigt nur der Coverage Finder in MySportmonks oder ein Test am ersten Spieltag nach der Winterpause.

## Empfehlung

Live-Punkte alle 15 Minuten als **provisorisch** anzeigen, final am Morgen nach der Runde neu berechnen.
Bei 6 Spielen pro Runde kostet ein Poll alle 15 Minuten nur etwa 10 bis 20 Calls pro Spieltag.
