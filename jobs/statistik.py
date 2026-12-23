"""Sportmonks-Spiel in Zeilen für spieler_statistik umwandeln (DAT-03, FSL-18).

Rein, ohne API und ohne Datenbank. Kontrolliert an 65 echten Spielen der Saison 2026/27.
"""

from __future__ import annotations

from .importieren import POSITIONEN

STARTELF = 11            # lineups.type_id; 12 = Bank

# Sportmonks developer_name -> Spalte. Fehlt ein Wert in einem Spiel, heisst das 0.
FELDER = {
    "MINUTES_PLAYED": "minuten", "GOALS": "tore", "ASSISTS": "assists", "SAVES": "paraden",
    "PENALTIES_SAVED": "penalty_gehalten", "PENALTIES_MISSES": "penalty_verschossen",
    "GOALS_CONCEDED": "gegentore",               # nur Gegentore, während der Spieler auf dem Platz stand
    "OWN_GOALS": "eigentore",
}


def _werte(eintrag: dict) -> dict:
    w = {}
    for d in eintrag.get("details") or []:
        name = (d.get("type") or {}).get("developer_name")
        wert = (d.get("data") or {}).get("value")
        if name and isinstance(wert, int | float):   # einzelne Typen liefern Objekte, die brauchen wir nicht
            w[name] = int(wert)
    return w


def spieler_statistik(fixture: dict, live: bool) -> list[dict]:
    """Eine Zeile pro Spieler im Aufgebot, mit spieler_sm und verein_sm statt unserer IDs."""
    zeilen = []
    for e in fixture.get("lineups") or []:
        if not e.get("player_id") or not e.get("team_id"):
            continue
        w = _werte(e)
        zeile = {spalte: w.get(name, 0) for name, spalte in FELDER.items()}
        if live and "MINUTES_PLAYED" not in w and e.get("type_id") == STARTELF:
            zeile["minuten"] = None              # spielt, aber die Minuten fehlen noch (PKT-05)
        # Gelb-Rot zählt als eine Rote Karte, die Verwarnung davor nicht zusätzlich (wie bei FPL)
        gelb_rot = w.get("YELLOWRED_CARDS", 0)
        zeile["rot"] = min(1, w.get("REDCARDS", 0) + gelb_rot)
        zeile["gelb"] = 0 if zeile["rot"] else min(1, w.get("YELLOWCARDS", 0))
        zeilen.append(zeile | {"spieler_sm": e["player_id"], "verein_sm": e["team_id"],
                               "name": e.get("player_name"), "position": POSITIONEN.get(e.get("position_id"))})
    return zeilen
