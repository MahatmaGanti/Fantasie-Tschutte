"""Import-Job Stammdaten: Saison, Vereine, Spieler, Spielplan, Verletzungen und Sperren.

Holt die Daten bei Sportmonks und schreibt sie mit dem Secret Key nach Supabase.
Idempotent: Jeder Datensatz wird über seine sportmonks_id abgeglichen (DAT-06),
ein zweiter Lauf ändert nur, was sich geändert hat.

Aufruf:
    python -m jobs.importieren                 Daten holen und schreiben
    python -m jobs.importieren --trocken       nur holen und zusammenfassen, nichts schreiben
    python -m jobs.importieren --aus-cache     nur lokalen Cache verwenden, keine API-Calls
    python -m jobs.importieren --platzhalterpreise
                                               Spielern ohne Preis einen Testpreis geben
                                               (bis die echten Preise per CSV kommen)
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from dotenv import load_dotenv

from . import datenbank
from .sportmonks import Sportmonks, SportmonksFehler

# Sportmonks position_id -> unsere Position
POSITIONEN = {24: "TH", 25: "VE", 26: "MF", 27: "ST"}

# Sportmonks state_id -> spiel_status
SPIEL_STATUS = {
    1: "geplant", 13: "geplant", 16: "geplant", 26: "geplant",          # NS, TBA, verspätet, pending
    2: "live", 3: "live", 4: "live", 6: "live", 9: "live", 21: "live",
    22: "live", 23: "live", 25: "live", 18: "live", 19: "live",
    5: "beendet", 7: "beendet", 8: "beendet", 14: "beendet", 17: "beendet",
    10: "verschoben", 11: "verschoben", 15: "verschoben",               # verschoben, unterbrochen, abgebrochen
    12: "abgesagt", 20: "abgesagt",
}

AUSFALL_TYP = {"injury": "verletzung", "suspended": "sperre"}


@dataclass
class Stammdaten:
    saison: dict
    vereine: list[dict] = field(default_factory=list)
    spieler: list[dict] = field(default_factory=list)       # mit verein_sm
    runden: list[dict] = field(default_factory=list)
    spiele: list[dict] = field(default_factory=list)        # mit runde_nummer, heim_sm, gast_sm
    ausfaelle: list[dict] = field(default_factory=list)     # mit spieler_sm
    hinweise: list[str] = field(default_factory=list)
    mehrfach: dict[int, set[int]] = field(default_factory=dict)    # Spieler in mehreren Kadern -> Vereine


# Umwandeln (rein, ohne API und ohne Datenbank, darum gut testbar) -----------

def utc(text: str | None) -> str | None:
    """Sportmonks liefert 'YYYY-MM-DD HH:MM:SS' in UTC."""
    if not text:
        return None
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).isoformat()


def saison_name(name: str) -> str:
    """'2026/2027' -> '2026/27'"""
    a, _, b = name.partition("/")
    return f"{a}/{b[-2:]}" if b else name


def verein_zeile(team: dict) -> dict:
    return {"sportmonks_id": team["id"], "name": team["name"],
            "kuerzel": (team.get("short_code") or team["name"])[:3].upper()}


def spieler_zeile(eintrag: dict, verein_sm: int) -> dict | None:
    p = eintrag.get("player") or {}
    pos = POSITIONEN.get(p.get("position_id") or eintrag.get("position_id"))
    if not p or not pos:
        return None
    name = p.get("display_name") or p.get("common_name") or p.get("name")
    return {
        "sportmonks_id": p["id"],
        "verein_sm": verein_sm,
        "vorname": p.get("firstname"),
        "nachname": p.get("lastname"),
        "anzeigename": name,
        "position": pos,
        "geburtsdatum": p.get("date_of_birth"),
        "aktiv": True,
    }


def tore(fixture: dict) -> tuple[int | None, int | None]:
    heim = gast = None
    for s in fixture.get("scores") or []:
        if s.get("description") == "CURRENT":
            if s["score"]["participant"] == "home":
                heim = s["score"]["goals"]
            else:
                gast = s["score"]["goals"]
    return heim, gast


def spiel_zeile(fixture: dict, runde_nummer: int) -> dict | None:
    teilnehmer = {t["meta"]["location"]: t["id"] for t in fixture.get("participants") or []}
    if "home" not in teilnehmer or "away" not in teilnehmer:
        return None
    status = SPIEL_STATUS.get(fixture.get("state_id"), "geplant")
    heim, gast = tore(fixture) if status in ("live", "beendet") else (None, None)
    return {
        "sportmonks_id": fixture["id"],
        "runde_nummer": runde_nummer,
        "heim_sm": teilnehmer["home"],
        "gast_sm": teilnehmer["away"],
        "anpfiff": utc(fixture.get("starting_at")),
        "status": status,
        "tore_heim": heim,
        "tore_gast": gast,
    }


def ausfall_zeile(s: dict, saisonbeginn: str) -> dict | None:
    """Nur Ausfälle, die diese Saison betreffen."""
    typ = AUSFALL_TYP.get(s.get("category"))
    if not typ or not s.get("start_date"):
        return None
    if s.get("completed") and (s.get("end_date") or "") < saisonbeginn:
        return None
    return {
        "sportmonks_id": s["id"],
        "spieler_sm": s["player_id"],
        "typ": typ,
        "grund": (s.get("type") or {}).get("name"),
        "von": s["start_date"],
        "bis": s.get("end_date"),
    }


def platzhalterpreis(sportmonks_id: int, position: str) -> float:
    """Testpreis zwischen 4.0 und 10.0 Mio., stabil pro Spieler. Nicht die echten Preise."""
    basis = {"TH": 4.0, "VE": 4.0, "MF": 4.5, "ST": 5.0}[position]
    h = int(hashlib.sha1(str(sportmonks_id).encode()).hexdigest(), 16) % 100
    # Wenige teure, viele günstige Spieler
    zuschlag = round((h / 100) ** 2 * (10 - basis) * 2) / 2
    return min(10.0, basis + zuschlag)


# Holen ----------------------------------------------------------------------

def holen(sm: Sportmonks) -> Stammdaten:
    s = sm.aktuelle_saison()
    daten = Stammdaten(saison={"sportmonks_id": s["id"], "name": saison_name(s["name"]), "aktiv": True})

    teams = sm.vereine(s["id"])
    daten.vereine = [verein_zeile(t) for t in teams]

    if not teams:
        raise SportmonksFehler("Sportmonks liefert keine Vereine")

    neuster: dict[int, tuple[int, dict]] = {}        # Spieler -> (ID des Kadereintrags, Zeile)
    for t in teams:
        kader = sm.kader(s["id"], t["id"])
        if not kader:
            # Sonst würden alle Spieler des Vereins fälschlich deaktiviert (DAT-05)
            raise SportmonksFehler(f"Sportmonks liefert kein Kader für {t['name']}")
        for eintrag in kader:
            z = spieler_zeile(eintrag, t["id"])
            if z is None:
                daten.hinweise.append(f"Ohne Position übersprungen: {(eintrag.get('player') or {}).get('display_name')} ({t['name']})")
                continue
            # Wer während der Saison innerhalb der Liga wechselt, steht in beiden Kadern: der neuste Eintrag gilt
            sm_id, nr = z["sportmonks_id"], eintrag.get("id") or 0
            if sm_id in neuster:
                daten.mehrfach.setdefault(sm_id, {neuster[sm_id][1]["verein_sm"]}).add(t["id"])
            if sm_id not in neuster or nr > neuster[sm_id][0]:
                neuster[sm_id] = (nr, z)
    daten.spieler = [z for _, z in neuster.values()]

    runden = {}
    for stage in sm.spielplan(s["id"]):
        for r in stage.get("rounds") or []:
            try:
                nummer = int(r["name"])
            except (TypeError, ValueError):
                daten.hinweise.append(f"Runde ohne Nummer übersprungen: {r.get('name')}")
                continue
            # Ab Runde 34 haben Meister- und Abstiegsrunde dieselbe Nummer: erste sportmonks_id gilt
            runden.setdefault(nummer, {"nummer": nummer, "sportmonks_id": r["id"]})
            for f in r.get("fixtures") or []:
                z = spiel_zeile(f, nummer)
                if z:
                    daten.spiele.append(z)
    daten.runden = [runden[n] for n in sorted(runden)]

    for t in teams:
        for a in sm.ausfaelle(t["id"]):
            z = ausfall_zeile(a, s.get("starting_at") or "")
            if z and z["spieler_sm"] in neuster:
                daten.ausfaelle.append(z)
    return daten


# Schreiben ------------------------------------------------------------------

def _upsert(db, tabelle: str, zeilen: list[dict], konflikt: str = "sportmonks_id") -> dict:
    """Upsert und Zuordnung sportmonks_id -> id zurückgeben."""
    ids = {}
    for teil in datenbank.stueckweise(zeilen):
        res = db.table(tabelle).upsert(teil, on_conflict=konflikt).execute()
        for z in res.data:
            if "sportmonks_id" in z:
                ids[z["sportmonks_id"]] = z["id"]
    return ids


def verein_nach_einsatz(vereine: set[int], neuster: int, einsaetze: list[int]) -> int:
    """Aktueller Verein eines Spielers, der in mehreren Kadern steht.

    einsaetze: Vereine seiner Aufgebote, das jüngste zuerst. Hat er beim neusten Kadereintrag schon
    im Aufgebot gestanden, gilt das letzte Aufgebot (so stimmt auch die Rückkehr aus einer Leihe).
    Sonst ist der Wechsel frisch, und der neuste Kadereintrag gilt.
    """
    einsaetze = [v for v in einsaetze if v in vereine]
    return einsaetze[0] if neuster in einsaetze else neuster


def vereine_klaeren(db, d: Stammdaten, verein_id: dict[int, int]):
    if not d.mehrfach:
        return
    sm_von = {v: k for k, v in verein_id.items()}
    zeilen = datenbank.alle(lambda: db.table("spieler_statistik")
                            .select("spiel_id,spieler_id,verein_id,spieler!inner(sportmonks_id),spiel!inner(anpfiff)")
                            .in_("spieler.sportmonks_id", list(d.mehrfach)).order("spiel_id").order("spieler_id"))
    zeilen.sort(key=lambda z: z["spiel"]["anpfiff"] or "", reverse=True)
    for s in d.spieler:
        if s["sportmonks_id"] in d.mehrfach:
            einsaetze = [sm_von.get(z["verein_id"]) for z in zeilen
                         if z["spieler"]["sportmonks_id"] == s["sportmonks_id"]]
            s["verein_sm"] = verein_nach_einsatz(d.mehrfach[s["sportmonks_id"]], s["verein_sm"], einsaetze)


def schreiben(db, d: Stammdaten, platzhalterpreise: bool = False) -> dict:
    # Neue Saison: die bisherige zuerst abschalten, es darf nur eine aktive geben
    db.table("saison").update({"aktiv": False}).eq("aktiv", True) \
        .or_(f"sportmonks_id.is.null,sportmonks_id.neq.{int(d.saison['sportmonks_id'])}").execute()
    saison_id = _upsert(db, "saison", [d.saison])[d.saison["sportmonks_id"]]

    runden = db.table("spielrunde").upsert(
        [{"saison_id": saison_id, **r} for r in d.runden], on_conflict="saison_id,nummer").execute().data
    runde_id = {r["nummer"]: r["id"] for r in runden}

    verein_id = _upsert(db, "verein", d.vereine)
    vereine_klaeren(db, d, verein_id)

    spieler = [{k: v for k, v in z.items() if k != "verein_sm"} | {"verein_id": verein_id[z["verein_sm"]]}
               for z in d.spieler]
    spieler_id = _upsert(db, "spieler", spieler)

    # Spieler, die in keinem Kader mehr stehen, deaktivieren statt löschen (DAT-04)
    bisher = datenbank.alle(lambda: db.table("spieler").select("id,sportmonks_id").eq("aktiv", True).order("id"))
    weg = [z["id"] for z in bisher if z["sportmonks_id"] not in spieler_id]
    for teil in datenbank.stueckweise(weg, 100):
        db.table("spieler").update({"aktiv": False}).in_("id", teil).execute()

    # Ein Spiel bleibt in seiner ursprünglichen Runde, auch wenn es verschoben wird (PKT-07)
    bisherige_runde = {z["sportmonks_id"]: z["spielrunde_id"] for z in datenbank.alle(
        lambda: db.table("spiel").select("id,sportmonks_id,spielrunde_id").order("id"))}
    spiele = [{
        "sportmonks_id": z["sportmonks_id"],
        "spielrunde_id": bisherige_runde.get(z["sportmonks_id"], runde_id[z["runde_nummer"]]),
        "heim_verein_id": verein_id[z["heim_sm"]],
        "gast_verein_id": verein_id[z["gast_sm"]],
        "anpfiff": z["anpfiff"], "status": z["status"],
        "tore_heim": z["tore_heim"], "tore_gast": z["tore_gast"],
    } for z in d.spiele if z["heim_sm"] in verein_id and z["gast_sm"] in verein_id]
    _upsert(db, "spiel", spiele)

    ausfaelle = [{k: v for k, v in z.items() if k != "spieler_sm"} | {"spieler_id": spieler_id[z["spieler_sm"]]}
                 for z in d.ausfaelle]
    _upsert(db, "spieler_ausfall", ausfaelle)
    # Liefert Sportmonks einen offenen Ausfall nicht mehr, ist er vorbei (FSL-19)
    geliefert = {z["sportmonks_id"] for z in ausfaelle}
    gestern = (date.today() - timedelta(days=1)).isoformat()
    offen = datenbank.alle(lambda: db.table("spieler_ausfall").select("id,sportmonks_id,von").is_("bis", "null").order("id"))
    beendet = [z["id"] for z in offen if z["sportmonks_id"] not in geliefert]
    for teil in datenbank.stueckweise(beendet, 100):
        db.table("spieler_ausfall").update({"bis": gestern}).in_("id", teil).execute()

    preise = 0
    if platzhalterpreise:
        ohne = db.table("spieler").select("id,sportmonks_id,position").is_("preis", "null").execute().data
        for z in ohne:
            db.table("spieler").update({"preis": platzhalterpreis(z["sportmonks_id"], z["position"])}) \
                .eq("id", z["id"]).execute()
        preise = len(ohne)

    return {"saison_id": saison_id, "runden": len(runden), "vereine": len(verein_id),
            "spieler": len(spieler_id), "deaktiviert": len(weg), "spiele": len(spiele),
            "ausfaelle": len(ausfaelle), "platzhalterpreise": preise}


def zusammenfassung(d: Stammdaten) -> dict:
    heute = date.today().isoformat()
    return {
        "saison": d.saison["name"], "vereine": len(d.vereine), "spieler": len(d.spieler),
        "spieler_pro_position": {p: sum(1 for s in d.spieler if s["position"] == p) for p in POSITIONEN.values()},
        "runden": len(d.runden), "spiele": len(d.spiele),
        "spiele_beendet": sum(1 for s in d.spiele if s["status"] == "beendet"),
        "ausfaelle": len(d.ausfaelle),
        "ausfaelle_laufend": sum(1 for a in d.ausfaelle if a["von"] <= heute and (a["bis"] is None or a["bis"] >= heute)),
        "hinweise": len(d.hinweise),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--trocken", action="store_true", help="nichts schreiben")
    ap.add_argument("--aus-cache", action="store_true", help="keine API-Calls, nur .cache/sportmonks")
    ap.add_argument("--platzhalterpreise", action="store_true", help="Testpreise für Spieler ohne Preis")
    args = ap.parse_args(argv)
    load_dotenv()

    sm = Sportmonks(max_alter=None if args.aus_cache else timedelta(hours=12), nur_cache=args.aus_cache)
    try:
        d = holen(sm)
    except SportmonksFehler as e:
        if not args.trocken and (db := datenbank.verbinden()):
            try:
                with datenbank.lauf(db, "stammdaten"):
                    raise
            except SportmonksFehler:
                pass
        print(f"Import abgebrochen: {e}", file=sys.stderr)
        return 1                                  # Fehlerstatus: GitHub benachrichtigt per E-Mail
    info = zusammenfassung(d)
    print(f"Sportmonks: {sm.calls} API-Calls")
    for k, v in info.items():
        print(f"  {k}: {v}")
    for h in d.hinweise[:20]:
        print(f"  Hinweis: {h}")
    if args.trocken:
        return 0

    db = datenbank.verbinden()
    if db is None:
        print("SUPABASE_SECRET_KEY fehlt in .env, nichts geschrieben.", file=sys.stderr)
        return 2
    with datenbank.lauf(db, "stammdaten") as info:
        ergebnis = schreiben(db, d, platzhalterpreise=args.platzhalterpreise)
        info["details"] = ergebnis | {"api_calls": sm.calls}
        info["meldung"] = "; ".join(d.hinweise)
    print("Geschrieben:", ergebnis)
    return 0


if __name__ == "__main__":
    sys.exit(main())
