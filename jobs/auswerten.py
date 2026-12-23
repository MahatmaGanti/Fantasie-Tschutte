"""Auswertung: Runden sperren, Statistiken holen, Punkte rechnen, Runden festschreiben.

Ablauf wie in docs/datenmodell.md, «Wie eine Runde durch die Tabellen läuft». Jeder Lauf
rechnet alle Runden neu, deren Deadline vorbei ist und die noch nicht final sind. Er ist
idempotent (DAT-06): Ein zweiter Lauf mit denselben Daten ändert nichts.

Aufruf:
    python -m jobs.auswerten                  alles, was ansteht
    python -m jobs.auswerten --schleife       während der Spiele alle 15 Minuten wiederholen (PKT-05)
    python -m jobs.auswerten --runde 19       nur diese Runde, auch wenn sie schon final ist
    python -m jobs.auswerten --nur-punkte     ohne Sportmonks, nur neu rechnen
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

from fantasy import punkte as pkt
from fantasy import zeit

from . import datenbank
from .importieren import spiel_zeile
from .sportmonks import Sportmonks
from .statistik import spieler_statistik

INTERVALL = timedelta(minutes=15)
FENSTER_VOR_DEADLINE = timedelta(minutes=75)     # so früh startet die Schleife
MAX_SCHLEIFE = timedelta(hours=5, minutes=15)    # GitHub bricht einen Job nach 6 Stunden ab
NACHKONTROLLE = timedelta(days=3)                # so lange werden Korrekturen von Sportmonks geholt (PKT-06)
RUNDENDAUER = timedelta(days=5)                  # spätere Spiele einer Runde sind Nachholspiele
FINAL_UHRZEIT = 5                                # «am Morgen nach dem letzten Spiel» (PKT-04), Schweizer Zeit

WERTE = ("minuten", "tore", "assists", "paraden", "penalty_gehalten", "penalty_verschossen",
         "gegentore", "gelb", "rot", "eigentore")


def _t(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


# Regeln für den Ablauf (rein, ohne API und Datenbank) ------------------------

def spiel_offen(spiel: dict, deadline: datetime) -> bool:
    """Läuft das Spiel, oder steht es in dieser Runde noch bevor? Nachholspiele zählen nicht als offen."""
    if spiel["status"] == "live":
        return True
    anpfiff = _t(spiel["anpfiff"])
    return spiel["status"] == "geplant" and anpfiff is not None and anpfiff <= deadline + RUNDENDAUER


def runden_status(spiele: list[dict], deadline: datetime, jetzt: datetime) -> str:
    """laufend, provisorisch oder final (PKT-04). Verschobene Spiele halten die Runde provisorisch."""
    # Wird ein abgebrochenes Spiel unter einer neuen Sportmonks-ID nachgeholt, ersetzt das neue das alte
    gespielt = {(s.get("heim_verein_id"), s.get("gast_verein_id")) for s in spiele if s["status"] == "beendet"}
    spiele = [s for s in spiele if s["status"] != "verschoben" or s.get("heim_verein_id") is None
              or (s["heim_verein_id"], s["gast_verein_id"]) not in gespielt]
    if any(spiel_offen(s, deadline) for s in spiele):
        return "laufend"
    if not spiele or any(s["status"] not in ("beendet", "abgesagt") for s in spiele):
        return "provisorisch"
    letzter = max((_t(s["anpfiff"]) for s in spiele if s["anpfiff"] and s["status"] == "beendet"), default=deadline)
    morgen = (letzter.astimezone(zeit.ZONE) + timedelta(days=1)).replace(hour=FINAL_UHRZEIT, minute=0, second=0,
                                                                         microsecond=0)
    return "final" if jetzt >= morgen else "provisorisch"


def abzurufende_tage(spiele: list[dict], hat_statistik: set[int], jetzt: datetime, alles: bool = False) -> list:
    """Spieltage, deren Statistik fehlt oder sich noch ändern kann, als Zeiträume (von, bis)."""
    tage = sorted({_t(s["anpfiff"]).astimezone(timezone.utc).date() for s in spiele
                   if s["anpfiff"] and _t(s["anpfiff"]) <= jetzt and s["status"] != "abgesagt"
                   and (alles or s["status"] in ("geplant", "live") or _t(s["anpfiff"]) > jetzt - NACHKONTROLLE
                        or (s["status"] == "beendet" and s["id"] not in hat_statistik))})
    bereiche: list = []
    for tag in tage:                              # benachbarte Tage zusammenfassen spart Abrufe
        if bereiche and tag - bereiche[-1][1] <= timedelta(days=2):
            bereiche[-1] = (bereiche[-1][0], tag)
        else:
            bereiche.append((tag, tag))
    return bereiche


def kader_fuer_punkte(eintraege: list[dict], spieler: dict[int, dict], statistik: dict[int, list[dict]],
                      offene_vereine: set[int]) -> list[dict]:
    """Kaderzeilen und Statistiken einer Runde in die Form bringen, die teampunkte() braucht."""
    kader = []
    for e in eintraege:
        zeilen = statistik.get(e["spieler_id"], [])
        s = spieler[e["spieler_id"]]
        kader.append({
            "id": e["spieler_id"], "platz": e["platz"], "position": s["position"],
            "captain": e["ist_captain"], "vize": e["ist_vize"],
            "punkte": sum(z["punkte"] or 0 for z in zeilen),
            # minuten null: steht live auf dem Platz, die Minuten fehlen nur noch
            "gespielt": any(z["minuten"] is None or z["minuten"] > 0 for z in zeilen),
            "offen": (zeilen[0]["verein_id"] if zeilen else s["verein_id"]) in offene_vereine,
        })
    return kader


# Datenbank -------------------------------------------------------------------

class Auswertung:
    def __init__(self, db, sm: Sportmonks | None, jetzt: datetime | None = None):
        self.db, self.sm = db, sm
        self.jetzt = jetzt or datetime.now(timezone.utc)
        self.hinweise: list[str] = []
        self.regeln = pkt.regeln_aus_tabelle(db.table("punkteregel").select("*").execute().data)
        self.runden = db.table("spielrunde").select("id,nummer,deadline,status,saison!inner(aktiv)") \
            .eq("saison.aktiv", True).order("nummer").execute().data
        self._spieler_laden()
        self.vereine = {v["sportmonks_id"]: v["id"] for v in
                        db.table("verein").select("id,sportmonks_id").execute().data}

    def _spieler_laden(self):
        zeilen = datenbank.alle(lambda: self.db.table("spieler")
                                .select("id,sportmonks_id,position,verein_id,aktiv").order("id"))
        self.spieler = {z["id"]: z for z in zeilen}
        self.spieler_sm = {z["sportmonks_id"]: z["id"] for z in zeilen}

    def gesperrt(self) -> list[dict]:
        return [r for r in self.runden if r["deadline"] and _t(r["deadline"]) <= self.jetzt]

    def spiele(self, runde_id: int) -> list[dict]:
        return self.db.table("spiel").select("*").eq("spielrunde_id", runde_id).order("id").execute().data

    # 1. Teams einfrieren und die nächste Runde anlegen (AUF-07, TRA-02)
    def einfrieren(self, runde: dict):
        vorher = [r for r in self.runden if r["nummer"] < runde["nummer"]]
        for r in vorher[-1:] + [runde]:
            self.db.rpc("runde_vorbereiten_alle", {"p_runde": r["id"]}).execute()

    # 2. Statistiken von Sportmonks (DAT-03, DAT-06, DAT-08)
    def statistik_holen(self, runde: dict, alles: bool = False) -> int:
        spiele = self.spiele(runde["id"])
        ids = [s["id"] for s in spiele]
        hat = {z["spiel_id"] for z in datenbank.alle(
            lambda: self.db.table("spieler_statistik").select("spiel_id,spieler_id").in_("spiel_id", ids)
            .order("spiel_id").order("spieler_id"))}
        nach_sm = {s["sportmonks_id"]: s for s in spiele}
        geholt = {}
        for von, bis in abzurufende_tage(spiele, hat, self.jetzt, alles):
            for f in self.sm.spiele_mit_statistik(von, bis):
                if f["id"] in nach_sm:
                    geholt[f["id"]] = f
        for sm_id, f in geholt.items():
            self._spiel_schreiben(nach_sm[sm_id], f, runde["nummer"])
        return len(geholt)

    def _spiel_schreiben(self, spiel: dict, f: dict, runde_nr: int):
        neu = spiel_zeile(f, runde_nr)
        status = spiel["status"]
        if neu:
            status = neu["status"]
            aenderung = {k: neu[k] for k in ("status", "tore_heim", "tore_gast", "anpfiff")
                         if neu[k] != spiel[k] and not (k == "anpfiff" and (not neu[k] or _t(neu[k]) == _t(spiel[k])))}
            if aenderung:
                self.db.table("spiel").update(aenderung).eq("id", spiel["id"]).execute()
        if status not in ("live", "beendet"):
            # Verschoben oder abgebrochen: bisherige Live-Werte zählen nicht
            self.db.table("spieler_statistik").delete().eq("spiel_id", spiel["id"]).eq("korrigiert", False).execute()
            return

        zeilen = spieler_statistik(f, live=status == "live")
        if not zeilen:
            self.hinweise.append(f"Spiel {spiel['id']} ({status}): Sportmonks liefert noch keine Aufstellung")
            return
        self._unbekannte_anlegen(zeilen)
        korrigiert = {z["spieler_id"] for z in self.db.table("spieler_statistik").select("spieler_id")
                      .eq("spiel_id", spiel["id"]).eq("korrigiert", True).execute().data}
        stand = "live" if status == "live" else "provisorisch"
        fertig, dabei = [], set()
        for z in zeilen:
            sid, vid = self.spieler_sm.get(z["spieler_sm"]), self.vereine.get(z["verein_sm"])
            if sid is None or vid is None:
                continue
            dabei.add(sid)
            if sid not in korrigiert:
                fertig.append({"spiel_id": spiel["id"], "spieler_id": sid, "verein_id": vid, "stand": stand,
                               "aktualisiert_am": self.jetzt.isoformat()} | {w: z[w] for w in WERTE})
        if status == "beendet":
            # Wer im Kader steht, aber nicht im Aufgebot war, hat 0 Minuten (FSL-18)
            clubs = {spiel["heim_verein_id"], spiel["gast_verein_id"]}
            fertig += [{"spiel_id": spiel["id"], "spieler_id": s["id"], "verein_id": s["verein_id"], "stand": stand,
                        "aktualisiert_am": self.jetzt.isoformat()} | dict.fromkeys(WERTE, 0)
                       for s in self.spieler.values()
                       if s["aktiv"] and s["verein_id"] in clubs and s["id"] not in dabei | korrigiert]
        self.db.table("spieler_statistik").upsert(fertig, on_conflict="spiel_id,spieler_id").execute()

    def _unbekannte_anlegen(self, zeilen: list[dict]):
        neu = []
        for z in zeilen:
            if z["spieler_sm"] in self.spieler_sm:
                continue
            if not z["position"] or z["verein_sm"] not in self.vereine:
                self.hinweise.append(f"Unbekannter Spieler ohne Position: {z['name']} ({z['spieler_sm']})")
                continue
            neu.append({"sportmonks_id": z["spieler_sm"], "verein_id": self.vereine[z["verein_sm"]],
                        "anzeigename": z["name"] or f"Spieler {z['spieler_sm']}", "position": z["position"]})
            self.hinweise.append(f"Neuer Spieler ohne Preis: {z['name']}")
        if neu:
            self.db.table("spieler").upsert(neu, on_conflict="sportmonks_id").execute()
            self._spieler_laden()

    # 3. Punkte rechnen (PKT-01, PKT-02)
    def punkte_rechnen(self, runde: dict, status: str) -> dict:
        spiele = self.spiele(runde["id"])
        statistik = self._spielerpunkte(spiele, final=status == "final")
        deadline = _t(runde["deadline"])
        offen = {v for s in spiele if spiel_offen(s, deadline) for v in (s["heim_verein_id"], s["gast_verein_id"])}

        eintraege: dict[str, list[dict]] = {}
        for e in datenbank.alle(lambda: self.db.table("kader_eintrag").select("*").eq("spielrunde_id", runde["id"])
                                .order("team_id").order("spieler_id")):
            eintraege.setdefault(e["team_id"], []).append(e)
        if not eintraege:
            return {"teams": 0}
        team_runden = {t["team_id"]: t for t in datenbank.alle(
            lambda: self.db.table("team_runde").select("*").eq("spielrunde_id", runde["id"]).order("team_id"))}
        chips = {c["team_id"]: c["chip"] for c in datenbank.alle(
            lambda: self.db.table("chip_einsatz").select("team_id,chip").eq("spielrunde_id", runde["id"]).order("team_id"))}

        kader_neu, teams_neu = [], []
        for team_id, zeilen in eintraege.items():
            kader = kader_fuer_punkte(zeilen, self.spieler, statistik, offen)
            erg = pkt.teampunkte(kader, chips.get(team_id))
            roh = {s["id"]: s["punkte"] for s in kader}
            for z in zeilen:
                faktor, p = erg.faktoren[z["spieler_id"]], roh[z["spieler_id"]]
                if (z["faktor"], z["punkte"]) != (faktor, p):
                    kader_neu.append(z | {"faktor": faktor, "punkte": p})
            t = team_runden[team_id]
            neu = {"punkte_brutto": erg.brutto, "punkte": erg.brutto - t["transfer_abzug"],
                   "provisorisch": status != "final"}
            if any(t[k] != v for k, v in neu.items()):
                teams_neu.append(t | neu | {"berechnet_am": self.jetzt.isoformat()})
        for teil in datenbank.stueckweise(kader_neu):
            self.db.table("kader_eintrag").upsert(teil, on_conflict="team_id,spielrunde_id,spieler_id").execute()
        for teil in datenbank.stueckweise(teams_neu):
            self.db.table("team_runde").upsert(teil, on_conflict="team_id,spielrunde_id").execute()
        return {"teams": len(eintraege), "teams_geaendert": len(teams_neu)}

    def _spielerpunkte(self, spiele: list[dict], final: bool) -> dict[int, list[dict]]:
        """Punkte aller Spieler der Runde schreiben; Rückgabe spieler_id -> Zeilen."""
        ids = [s["id"] for s in spiele]
        zeilen = datenbank.alle(lambda: self.db.table("spieler_statistik").select("*").in_("spiel_id", ids)
                                .order("spiel_id").order("spieler_id")) if ids else []
        neu, pro_spieler = [], {}
        for z in zeilen:
            p, detail, _ = pkt.spielerpunkte(z, self.spieler[z["spieler_id"]]["position"], self.regeln)
            stand = "final" if final else ("provisorisch" if z["stand"] == "final" else z["stand"])
            if (z["punkte"], z["punkte_detail"], z["stand"]) != (p, detail, stand):
                z |= {"punkte": p, "punkte_detail": detail, "stand": stand}
                neu.append(z)
            pro_spieler.setdefault(z["spieler_id"], []).append(z)
        for teil in datenbank.stueckweise(neu):
            self.db.table("spieler_statistik").upsert(teil, on_conflict="spiel_id,spieler_id").execute()
        return pro_spieler

    # 4. Status (PKT-04)
    def status_bestimmen(self, runde: dict) -> str:
        spiele = self.spiele(runde["id"])
        status = runden_status(spiele, _t(runde["deadline"]), self.jetzt)
        if status == "final":
            beendet = [s["id"] for s in spiele if s["status"] == "beendet"]
            hat = {z["spiel_id"] for z in datenbank.alle(
                lambda: self.db.table("spieler_statistik").select("spiel_id,spieler_id").in_("spiel_id", beendet)
                .order("spiel_id").order("spieler_id"))}
            if fehlt := set(beendet) - hat:
                self.hinweise.append(f"Runde {runde['nummer']}: {len(fehlt)} Spiele ohne Statistik, bleibt provisorisch")
                return "provisorisch"
        return status

    def runde_auswerten(self, runde: dict, statistik: bool = True, alles: bool = False) -> dict:
        self.einfrieren(runde)
        geholt = self.statistik_holen(runde, alles) if statistik and self.sm else 0
        status = self.status_bestimmen(runde)
        erg = self.punkte_rechnen(runde, status)
        if status != runde["status"]:
            self.db.table("spielrunde").update(
                {"status": status, "final_am": self.jetzt.isoformat() if status == "final" else None}
            ).eq("id", runde["id"]).execute()
            runde["status"] = status
        return {"status": status, "spiele_geholt": geholt} | erg


def naechstes_ereignis(db, jetzt: datetime) -> bool:
    """Lohnt sich die Schleife? Ja, wenn ein Spiel läuft, eben fertig wurde oder eine Deadline bald kommt."""
    von, bis = jetzt - timedelta(hours=2, minutes=45), jetzt + timedelta(minutes=30)
    spiele = db.table("spiel").select("id").gte("anpfiff", von.isoformat()).lte("anpfiff", bis.isoformat()) \
        .in_("status", ["geplant", "live", "beendet"]).limit(1).execute().data
    live = db.table("spiel").select("id").eq("status", "live").gte("anpfiff", (jetzt - timedelta(hours=5)).isoformat()) \
        .limit(1).execute().data
    deadline = db.table("spielrunde").select("id").gte("deadline", (jetzt - timedelta(minutes=95)).isoformat()) \
        .lte("deadline", (jetzt + FENSTER_VOR_DEADLINE).isoformat()).limit(1).execute().data
    return bool(spiele or live or deadline)


def durchlauf(db, sm, runde_nr: int | None = None, statistik: bool = True, jetzt: datetime | None = None) -> dict:
    a = Auswertung(db, sm, jetzt)
    runden = a.gesperrt()
    if runde_nr is not None:
        runden = [r for r in runden if r["nummer"] == runde_nr]
        if not runden:
            raise SystemExit(f"Runde {runde_nr} gibt es nicht oder ihre Deadline ist noch nicht vorbei.")
    else:
        runden = [r for r in runden if r["status"] != "final"]
    if not runden:
        return {}
    with datenbank.lauf(db, "auswertung", runden[0]["id"] if len(runden) == 1 else None) as info:
        for r in runden:
            info["details"][f"runde_{r['nummer']}"] = a.runde_auswerten(r, statistik, alles=runde_nr is not None)
        if sm:
            info["details"]["api_calls"] = sm.calls
        info["meldung"] = "; ".join(a.hinweise)
    for h in a.hinweise:
        print(f"  Hinweis: {h}")
    return info["details"]


def schleife(db, sm, schlafen=time.sleep) -> int:
    """Alle 15 Minuten auswerten, solange gespielt wird. Ein einzelner Fehler stoppt die Schleife nicht."""
    ende = datetime.now(timezone.utc) + MAX_SCHLEIFE
    while True:
        try:
            print(datetime.now(zeit.ZONE).strftime(zeit.DATUM_ZEIT), durchlauf(db, sm) or "nichts offen", flush=True)
            fehler = 0
        except Exception as e:                    # noqa: BLE001  (nächster Versuch in 15 Minuten, DAT-05)
            print(f"Fehler: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            fehler = 1
        jetzt = datetime.now(timezone.utc)
        if jetzt + INTERVALL > ende:
            return fehler
        try:
            weiter = naechstes_ereignis(db, jetzt)
        except Exception as e:                    # noqa: BLE001
            print(f"Fehler: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            weiter, fehler = True, 1
        if not weiter:
            return fehler
        schlafen(INTERVALL.total_seconds())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runde", type=int, help="nur diese Runde, auch wenn sie final ist")
    ap.add_argument("--nur-punkte", action="store_true", help="keine Statistiken holen, nur neu rechnen")
    ap.add_argument("--schleife", action="store_true", help="während der Spiele alle 15 Minuten wiederholen")
    args = ap.parse_args(argv)
    load_dotenv()

    db = datenbank.verbinden()
    if db is None:
        print("SUPABASE_SECRET_KEY fehlt, nichts gerechnet.", file=sys.stderr)
        return 2
    # max_alter 0: Live-Daten nie aus dem Cache
    sm = None if args.nur_punkte else Sportmonks(max_alter=timedelta(0))
    if args.schleife:
        return schleife(db, sm)
    print(durchlauf(db, sm, args.runde, statistik=not args.nur_punkte) or "Keine offene Runde, nichts zu tun.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
