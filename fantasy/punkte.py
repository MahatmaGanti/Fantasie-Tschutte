"""Punkte pro Spieler und Spiel (PKT-01, PKT-03, PKT-05, PKT-08).

Die Punktetabelle kommt aus der Tabelle punkteregel (aktion, position, punkte,
pro_anzahl). Fehlende Werte (live noch null) zählen nicht und machen das
Ergebnis provisorisch.
"""

from __future__ import annotations

# Standardwerte wie in der Migration (Spielregeln Abschnitt 7)
STANDARD = {
    ("minuten_unter_60", p): (1, 1) for p in ("TH", "VE", "MF", "ST")
} | {
    ("minuten_ab_60", p): (2, 1) for p in ("TH", "VE", "MF", "ST")
} | {
    ("tor", "TH"): (10, 1), ("tor", "VE"): (6, 1), ("tor", "MF"): (5, 1), ("tor", "ST"): (4, 1),
    ("zu_null", "TH"): (4, 1), ("zu_null", "VE"): (4, 1), ("zu_null", "MF"): (1, 1),
    ("paraden", "TH"): (1, 3), ("penalty_gehalten", "TH"): (5, 1),
    ("gegentore", "TH"): (-1, 2), ("gegentore", "VE"): (-1, 2),
} | {
    (a, p): (w, 1) for a, w in (("assist", 3), ("penalty_verschossen", -2), ("gelb", -1), ("rot", -3),
                                ("eigentor", -2)) for p in ("TH", "VE", "MF", "ST")
}

# Aktion -> Feld in spieler_statistik
FELDER = {"tor": "tore", "assist": "assists", "paraden": "paraden", "penalty_gehalten": "penalty_gehalten",
          "penalty_verschossen": "penalty_verschossen", "gelb": "gelb", "rot": "rot", "eigentor": "eigentore",
          "gegentore": "gegentore"}


def regeln_aus_tabelle(zeilen: list[dict]) -> dict:
    return {(z["aktion"], z["position"]): (z["punkte"], z["pro_anzahl"]) for z in zeilen}


def spielerpunkte(stat: dict, position: str, regeln: dict = STANDARD) -> tuple[int, dict, bool]:
    """(Punkte, Aufschlüsselung, vollständig) für eine Zeile spieler_statistik."""
    detail: dict[str, int] = {}
    vollstaendig = True

    def regel(aktion):
        return regeln.get((aktion, position))

    minuten = stat.get("minuten")
    if minuten is None:
        return 0, {}, False
    if minuten <= 0:
        return 0, {}, True
    aktion = "minuten_ab_60" if minuten >= 60 else "minuten_unter_60"
    if r := regel(aktion):
        detail["minuten"] = r[0]

    for aktion, feld in FELDER.items():
        r = regel(aktion)
        if not r:
            continue
        wert = stat.get(feld)
        if wert is None:
            vollstaendig = False
            continue
        p = (wert // r[1]) * r[0]
        if p:
            detail[aktion] = p

    if (r := regel("zu_null")) and minuten >= 60:
        if stat.get("gegentore") is None:
            vollstaendig = False
        elif stat["gegentore"] == 0:
            detail["zu_null"] = r[0]

    return sum(detail.values()), detail, vollstaendig
