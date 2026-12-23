"""Punkte pro Spieler und Spiel (PKT-01, PKT-03, PKT-05, PKT-08) und pro Team (PKT-02, AUF-08, AUF-09, CHP-05).

Die Punktetabelle kommt aus der Tabelle punkteregel (aktion, position, punkte,
pro_anzahl). Fehlende Werte (live noch null) zählen nicht und machen das
Ergebnis provisorisch.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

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


# Reihenfolge und Namen für Aufschlüsselung und Regelseite
AKTIONEN = {
    "minuten_unter_60": "Einsatz unter 60 Minuten", "minuten_ab_60": "Einsatz ab 60 Minuten",
    "tor": "Tor", "assist": "Assist", "zu_null": "Zu null (mind. 60 Minuten)", "paraden": "Paraden",
    "penalty_gehalten": "Penalty gehalten", "gegentore": "Gegentore", "penalty_verschossen": "Penalty verschossen",
    "gelb": "Gelbe Karte", "rot": "Rote Karte", "eigentor": "Eigentor",
}
DETAIL_NAMEN = AKTIONEN | {"minuten": "Einsatzminuten", "tor": "Tore", "assist": "Assists", "zu_null": "Zu null",
                           "eigentor": "Eigentore"}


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


# Team -------------------------------------------------------------------------

@dataclass
class Teampunkte:
    faktoren: dict[int, int]                      # spieler_id -> 0, 1, 2 oder 3
    brutto: int                                   # vor Transferabzug
    wechsel: list[tuple[int, int]] = field(default_factory=list)   # (raus, rein)


def _elf_gueltig(positionen: Counter) -> bool:
    """Gleiche Grenzen wie bei der Aufstellung (AUF-02)."""
    return positionen["TH"] == 1 and positionen["VE"] >= 3 and positionen["ST"] >= 1


def auto_wechsel(elf: list[dict], bank: list[dict]) -> list[tuple[int, int]]:
    """Startelf-Spieler ohne Einsatzminute durch die Bank ersetzen (AUF-08).

    Die Bank kommt in ihrer Reihenfolge dran. Jeder Bankspieler, der gespielt hat, ersetzt
    den ersten fehlenden Spieler, bei dem die Formation gültig bleibt. Fehlende ohne
    passenden Ersatz bleiben mit 0 Punkten in der Elf.
    """
    fehlt = [s for s in elf if not s["gespielt"] and not s["offen"]]
    positionen = Counter(s["position"] for s in elf)
    wechsel = []
    for ersatz in bank:
        if not ersatz["gespielt"]:
            continue
        for raus in fehlt:
            neu = positionen.copy()
            neu[raus["position"]] -= 1
            neu[ersatz["position"]] += 1
            if _elf_gueltig(neu):
                positionen = neu
                fehlt.remove(raus)
                wechsel.append((raus["id"], ersatz["id"]))
                break
    return wechsel


def teampunkte(kader: list[dict], chip: str | None = None) -> Teampunkte:
    """Punkte eines Teams in einer Runde, noch ohne Transferabzug (PKT-02).

    kader: 15 dicts mit id, platz (1 bis 11 Elf, 12 bis 15 Bank), position, captain, vize,
    punkte, gespielt (mind. 1 Minute) und offen (sein Spiel steht in dieser Runde noch bevor
    oder läuft). Solange ein Spiel offen ist, wird für den Spieler nicht gewechselt.
    """
    kader = sorted(kader, key=lambda s: s["platz"])
    elf, bank = kader[:11], kader[11:]
    faktoren = {s["id"]: 1 for s in elf} | {s["id"]: 0 for s in bank}
    wechsel = []
    if chip == "bench_boost":
        faktoren |= {s["id"]: 1 for s in bank}          # alle 15 zählen, darum keine Wechsel
    else:
        wechsel = auto_wechsel(elf, bank)
        for raus, rein in wechsel:
            faktoren[raus], faktoren[rein] = 0, 1

    captain = next((s for s in elf if s["captain"]), None)
    vize = next((s for s in elf if s["vize"]), None)
    mal = 3 if chip == "triple_captain" else 2
    if captain and (captain["gespielt"] or captain["offen"]):
        faktoren[captain["id"]] = mal
    elif vize and (vize["gespielt"] or vize["offen"]):
        faktoren[vize["id"]] = mal                      # AUF-09

    brutto = sum(faktoren[s["id"]] * s["punkte"] for s in kader)
    return Teampunkte(faktoren, brutto, wechsel)
