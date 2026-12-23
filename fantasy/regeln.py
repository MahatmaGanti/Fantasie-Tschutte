"""Kader-, Aufstellungs- und Chipregeln für klare Fehlermeldungen (KAD, AUF, CHP).

Die Datenbank prüft dieselben Regeln verbindlich (QA-12). Hier geht es darum,
dem Manager vor dem Speichern in Klartext zu sagen, was nicht passt (KAD-05, UI-13).
Ein Spieler ist ein dict mit mindestens id, position, preis und verein_id.
"""

from __future__ import annotations

from collections import Counter

BUDGET = 100.0
KADER_SOLL = {"TH": 2, "VE": 5, "MF": 5, "ST": 3}
MAX_PRO_VEREIN = 3
CHIPS = {"wildcard": "Wildcard", "free_hit": "Free Hit", "triple_captain": "Triple Captain",
         "bench_boost": "Bench Boost"}
CHIP_TEXT = {"wildcard": "Unbegrenzt gratis Transfers, das neue Kader bleibt.",
             "free_hit": "Unbegrenzt gratis Transfers, nach der Runde kommt dein altes Kader zurück.",
             "triple_captain": "Der Captain zählt dreifach statt doppelt.",
             "bench_boost": "Auch die 4 Bankspieler holen Punkte."}
LETZTE_RUNDE_ERSTES_SET = 33


def kaderwert(spieler: list[dict]) -> float:
    return round(sum(float(s["preis"]) for s in spieler), 1)


def kader_fehler(spieler: list[dict], neu_ids: set[int] | None = None) -> list[str]:
    """Alle verletzten Kaderregeln, leer wenn das Kader gültig ist.

    neu_ids: Zugänge dieser Runde. Nur sie dürfen einen Verein nicht über 3 bringen
    (Vereinswechsel wie FPL, Entscheid 20.12.2026). Ohne Angabe gelten alle als neu.
    """
    fehler = []
    ids = [s["id"] for s in spieler]
    if len(ids) != len(set(ids)):
        fehler.append("Jeder Spieler darf nur einmal im Kader sein.")
    if len(spieler) != 15:
        fehler.append(f"Ein Kader braucht genau 15 Spieler, jetzt sind es {len(spieler)}.")
    pro_pos = Counter(s["position"] for s in spieler)
    falsch = [f"{pro_pos.get(p, 0)} {p} statt {n}" for p, n in KADER_SOLL.items() if pro_pos.get(p, 0) != n]
    if falsch:
        fehler.append("Ein Kader braucht 2 TH, 5 VE, 5 MF und 3 ST. Jetzt: " + ", ".join(falsch) + ".")
    neu = set(ids) if neu_ids is None else neu_ids
    pro_verein = Counter(s["verein_id"] for s in spieler)
    for verein, anzahl in pro_verein.items():
        if anzahl > MAX_PRO_VEREIN and any(s["verein_id"] == verein and s["id"] in neu for s in spieler):
            name = next((s.get("verein") for s in spieler if s["verein_id"] == verein), None) or "einem Verein"
            fehler.append(f"Maximal {MAX_PRO_VEREIN} Spieler pro Verein. Von {name} wären es {anzahl}.")
    ohne = [s.get("anzeigename", str(s["id"])) for s in spieler
            if s["id"] in neu and (s.get("preis") is None or s.get("aktiv") is False)]
    if ohne:
        fehler.append("Nicht kaufbar: " + ", ".join(ohne) + ".")
    wert = sum(float(s["preis"] or 0) for s in spieler)
    if wert > BUDGET + 1e-9:
        fehler.append(f"Das Kader kostet {wert:.1f} Mio., das Budget ist {BUDGET:.0f} Mio.")
    return fehler


GRATIS_MAX = 5
KOSTEN_PRO_TRANSFER = 4


def gratis_transfers(vorher: int, gebraucht: int) -> int:
    """Gratis-Transfers der nächsten Runde: übrige plus 1, höchstens 5 (TRA-02)."""
    return min(GRATIS_MAX, max(0, vorher - gebraucht) + 1)


def transferkosten(alt: set[int], neu: set[int], bisher: list[dict], gratis: int, unbegrenzt: bool) -> dict:
    """Transfers der Runde nach dem Speichern und ihr Punkteabzug (TRA-02, TRA-03).

    bisher: schon gespeicherte Transfers der Runde. Gezählt wird gegen das Kader vom Rundenanfang,
    darum hebt ein Rückkauf einen Transfer wieder auf.
    """
    if not alt:                                    # erstes Kader
        return {"anzahl": 0, "bezahlt": 0, "abzug": 0, "gratis_uebrig": None}
    anfang = (alt - {t["spieler_rein_id"] for t in bisher}) | {t["spieler_raus_id"] for t in bisher}
    anzahl = len(neu - anfang)
    bezahlt = 0 if unbegrenzt else max(0, anzahl - gratis)
    return {"anzahl": anzahl, "bezahlt": bezahlt, "abzug": bezahlt * KOSTEN_PRO_TRANSFER,
            "gratis_uebrig": None if unbegrenzt else max(0, gratis - anzahl)}


def formation(startelf: list[dict]) -> str:
    n = Counter(s["position"] for s in startelf)
    return f"{n['VE']}-{n['MF']}-{n['ST']}"


def aufstellung_fehler(startelf: list[dict], bank: list[dict], captain: int | None, vize: int | None) -> list[str]:
    """Regeln für Startelf, Bank, Captain und Vize (AUF-01 bis AUF-03)."""
    fehler = []
    if len(startelf) != 11 or len(bank) != 4:
        fehler.append("Die Startelf hat 11 Spieler, die Bank 4.")
    n = Counter(s["position"] for s in startelf)
    if n["TH"] != 1:
        fehler.append("In der Startelf steht genau 1 Torhüter.")
    if n["VE"] < 3:
        fehler.append("In der Startelf stehen mindestens 3 Verteidiger.")
    if n["ST"] < 1:
        fehler.append("In der Startelf steht mindestens 1 Stürmer.")
    elf = {s["id"] for s in startelf}
    if captain is None or vize is None or captain == vize:
        fehler.append("Bestimme einen Captain und einen anderen Spieler als Vize-Captain.")
    elif captain not in elf or vize not in elf:
        fehler.append("Captain und Vize-Captain müssen in der Startelf stehen.")
    return fehler


def verfuegbare_chips(eingesetzt: list[dict], chip_haelfte: int) -> dict[str, bool]:
    """Pro Chip, ob er in dieser Saisonhälfte noch frei ist (CHP-01, CHP-02)."""
    benutzt = {c["chip"] for c in eingesetzt if c["haelfte"] == chip_haelfte}
    return {chip: chip not in benutzt for chip in CHIPS}
