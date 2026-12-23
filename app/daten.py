"""Lesezugriffe der Web-App auf Supabase (mit den Rechten des Besuchers, RLS gilt)."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from functools import wraps

from flask import abort, current_app, flash, g, jsonify, redirect, request, url_for

from fantasy import punkte, zeit
from fantasy.regeln import BUDGET, KADER_SOLL  # noqa: F401  (für Templates und Seiten)

from .supabase_client import current_user, get_supabase

POSITION_NAME = {"TH": "Torhüter", "VE": "Verteidiger", "MF": "Mittelfeld", "ST": "Sturm"}

# Vereinsfarben für die Trikot-Grafik (keine Logos, RB-07): Körper, Ärmel
VEREINSFARBEN = {
    "BAS": ("#c8102e", "#1d3c8f"), "GRA": ("#1e5aa8", "#ffffff"), "LAU": ("#0b2d6b", "#ffffff"),
    "LUG": ("#161616", "#ffffff"), "LUZ": ("#1d4f9c", "#ffffff"), "SFC": ("#7a1430", "#ffffff"),
    "SIO": ("#f4f4f4", "#c8102e"), "SG": ("#0f7a3d", "#ffffff"), "THU": ("#c8102e", "#ffffff"),
    "VAD": ("#c8102e", "#f4f4f4"), "YBO": ("#ffd400", "#161616"), "ZUR": ("#f4f4f4", "#1d4f9c"),
}


def farben(kuerzel: str | None) -> tuple[str, str]:
    return VEREINSFARBEN.get((kuerzel or "")[:3], ("#3f3f46", "#a1a1aa"))


def kurz_merken(sekunden: int):
    """Öffentliche Stammdaten kurz im Prozess behalten, statt sie bei jedem Aufruf zu holen (QA-04).

    Nur für Abfragen, die für alle Besucher gleich sind. In Tests ausgeschaltet.
    """
    def dekorator(f):
        speicher: dict = {}

        @wraps(f)
        def wrapper(*args):
            if current_app.testing:
                return f(*args)
            jetzt = time.monotonic()
            if args not in speicher or jetzt - speicher[args][0] > sekunden:
                speicher[args] = (jetzt, f(*args))
            return speicher[args][1]
        return wrapper
    return dekorator


def zahl(text, art=int):
    """Zahl aus der URL oder einem Formular, None bei Unsinn."""
    try:
        wert = art(str(text).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return wert if wert == wert and abs(wert) < 1e9 else None        # NaN und Riesenzahlen nicht


def login_noetig(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            if request.is_json:
                return jsonify(ok=False, fehler="Du bist nicht mehr angemeldet. Lade die Seite neu und melde dich an."), 401
            flash("Bitte melde dich zuerst an.", "info")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def ist_admin(user=None) -> bool:
    """Admin = app_metadata.rolle 'admin'. Setzen kann das nur der Service-Zugang (BEN-07)."""
    user = user if user is not None else current_user()
    return bool(user) and (getattr(user, "app_metadata", None) or {}).get("rolle") == "admin"


def admin_noetig(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            return redirect(url_for("auth.login", next=request.path))
        if not ist_admin():
            abort(403)
        return view(*args, **kwargs)
    return wrapper


@kurz_merken(600)
def _saison() -> str:
    rows = get_supabase().table("saison").select("name").eq("aktiv", True).execute().data
    return rows[0]["name"] if rows else ""


def saison() -> str:
    try:
        return _saison()
    except Exception:                             # auch die Fehlerseite braucht diesen Wert
        return ""


def naechste_runde() -> dict | None:
    if "naechste_runde" not in g:
        rows = get_supabase().table("v_naechste_runde").select("*").execute().data
        g.naechste_runde = rows[0] if rows else None
    return g.naechste_runde


@kurz_merken(30)
def runden() -> list[dict]:
    """Alle Runden der aktiven Saison, nach Nummer."""
    return get_supabase().table("spielrunde").select("id,nummer,deadline,status,final_am,saison!inner(aktiv)") \
        .eq("saison.aktiv", True).order("nummer").execute().data


def gesperrte_runden() -> list[dict]:
    """Runden, deren Deadline vorbei ist. Nur sie zeigen Punkte und fremde Teams (LIG-05)."""
    return [r for r in runden() if r["deadline"] and zeit.deadline_vorbei(r["deadline"])]


def runde_laeuft(runde: dict) -> bool:
    """Deadline vorbei, aber noch nicht alle Spiele fertig."""
    return runde["status"] in ("geplant", "laufend")


@kurz_merken(300)
def vereine() -> list[dict]:
    return get_supabase().table("verein").select("id,name,kuerzel").order("name").execute().data


@kurz_merken(300)
def punkteregeln() -> dict:
    return punkte.regeln_aus_tabelle(get_supabase().table("punkteregel").select("*").execute().data)


SPIEL_FELDER = ("id,anpfiff,status,tore_heim,tore_gast,spielrunde_id,heim_verein_id,gast_verein_id,"
                "heim:verein!spiel_heim_verein_id_fkey(name,kuerzel),gast:verein!spiel_gast_verein_id_fkey(name,kuerzel)")


@kurz_merken(30)
def spiele(runde_id: int) -> list[dict]:
    return get_supabase().table("spiel").select(SPIEL_FELDER).eq("spielrunde_id", runde_id) \
        .order("anpfiff").order("id").execute().data


def eigenes_team(user_id: str) -> dict | None:
    rows = get_supabase().table("team").select("*").eq("id", user_id).execute().data
    return rows[0] if rows else None


SORTIERUNG = {
    "preis": ("preis", True), "preis_auf": ("preis", False),
    "punkte": ("saisonpunkte", True), "punkte_auf": ("saisonpunkte", False),
    "name": ("anzeigename", False),
}


def spielerliste(position=None, verein_id=None, max_preis=None, suche=None, sort="preis",
                 limit=1000) -> list[dict]:
    q = get_supabase().table("v_spieler_liste").select("*").eq("aktiv", True).not_.is_("preis", "null")
    if position in KADER_SOLL:
        q = q.eq("position", position)
    if (vid := zahl(verein_id)) is not None:
        q = q.eq("verein_id", vid)
    if (grenze := zahl(max_preis, float)) is not None:
        q = q.lte("preis", grenze)
    if suche and suche.strip():
        q = q.ilike("anzeigename", f"%{suche.strip()[:50]}%")
    spalte, absteigend = SORTIERUNG.get(sort, SORTIERUNG["preis"])
    q = q.order(spalte, desc=absteigend).order("anzeigename")
    return q.limit(limit).execute().data


def restbudget(user_id: str) -> float | None:
    rows = get_supabase().table("v_team_budget").select("restbudget").eq("team_id", user_id).execute().data
    return float(rows[0]["restbudget"]) if rows else None


def kader(team_id: str, runde_id: int | None) -> tuple[list[dict], int | None]:
    """Kader der Runde, sonst das, welches die Datenbank für sie übernehmen wird.

    Der Job legt die neue Runde erst einige Minuten nach der Deadline an. Bis dahin gilt das
    neuste Kader, nach einem Free Hit das davor (CHP-05).
    """
    db = get_supabase()
    vorhanden = db.table("team_runde").select("spielrunde_id,spielrunde(nummer),chip_einsatz(chip),kader_eintrag(platz)") \
        .eq("team_id", team_id).eq("kader_eintrag.platz", 1).execute().data
    vorhanden = sorted((r for r in vorhanden if r["kader_eintrag"]), key=lambda r: -r["spielrunde"]["nummer"])
    if not vorhanden:
        return [], None
    rid = vorhanden[0]["spielrunde_id"]
    if any(r["spielrunde_id"] == runde_id for r in vorhanden):
        rid = runde_id
    elif len(vorhanden) > 1 and _chip(vorhanden[0]) == "free_hit":
        rid = vorhanden[1]["spielrunde_id"]
    eintraege = db.table("kader_eintrag").select("*").eq("team_id", team_id).eq("spielrunde_id", rid) \
        .order("platz").execute().data
    ids = [e["spieler_id"] for e in eintraege]
    info = {s["id"]: s for s in db.table("v_spieler_liste").select("*").in_("id", ids).execute().data}
    return [e | {"spieler": info[e["spieler_id"]]} for e in eintraege if e["spieler_id"] in info], rid


def _chip(team_runde: dict) -> str | None:
    c = team_runde.get("chip_einsatz")
    c = c[0] if isinstance(c, list) and c else c
    return c["chip"] if c else None


def rang(team_id: str) -> dict | None:
    """Eigene Zeile der Gesamtrangliste, dazu die Anzahl Teams."""
    db = get_supabase()
    rows = db.table("v_rangliste_gesamt").select("*").eq("team_id", team_id).execute().data
    if not rows:
        return None
    anzahl = db.table("v_rangliste_gesamt").select("team_id", count="exact").limit(1).execute().count
    return rows[0] | {"anzahl": anzahl}


def rundenpunkte(team_id: str, runde: dict) -> dict | None:
    """Ein Team in einer Runde nach der Deadline: Punkte pro Spieler mit Aufschlüsselung (PKT-08, LIG-05).

    None, wenn das Team in dieser Runde nicht mitspielt. RLS verhindert, dass fremde Teams
    vor der Deadline sichtbar sind.
    """
    db = get_supabase()
    zeilen = db.table("team_runde").select("*,chip_einsatz(chip)").eq("team_id", team_id) \
        .eq("spielrunde_id", runde["id"]).execute().data
    eintraege = db.table("kader_eintrag").select(
        "*,spieler(id,anzeigename,position,verein_id,verein(name,kuerzel))"
    ).eq("team_id", team_id).eq("spielrunde_id", runde["id"]).order("platz").execute().data
    if not zeilen or not eintraege:
        return None
    partien = {p["id"]: p for p in spiele(runde["id"])}
    statistik: dict[int, list[dict]] = {}
    if partien:
        for z in db.table("spieler_statistik").select("*").in_("spiel_id", list(partien)) \
                .in_("spieler_id", [e["spieler_id"] for e in eintraege]).execute().data:
            statistik.setdefault(z["spieler_id"], []).append(z)

    for e in eintraege:
        s = e["spieler"]
        eigene = statistik.get(e["spieler_id"], [])
        vid = eigene[0]["verein_id"] if eigene else s["verein_id"]
        e["spiele"] = [_aus_sicht(p, vid) | {"statistik": next((z for z in eigene if z["spiel_id"] == p["id"]), None)}
                       for p in partien.values() if vid in (p["heim_verein_id"], p["gast_verein_id"])]
        e["gespielt"] = any(z["minuten"] is None or z["minuten"] > 0 for z in eigene)
        e["zaehlt"] = None if e["faktor"] is None else e["faktor"] * (e["punkte"] or 0)
        # Startelf mit Faktor 0 = ausgewechselt, Bank mit Faktor > 0 = eingewechselt (AUF-08)
        e["wechsel"] = None if e["faktor"] is None else (
            "raus" if e["platz"] <= 11 and e["faktor"] == 0 else "rein" if e["platz"] > 11 and e["faktor"] > 0 else None)
    chip = _chip(zeilen[0])
    if chip == "bench_boost":
        for e in eintraege:
            e["wechsel"] = None
    return zeilen[0] | {"chip": chip, "eintraege": eintraege}


def _aus_sicht(spiel: dict, verein_id: int) -> dict:
    """Spiel mit Gegner aus Sicht eines Vereins."""
    heim = spiel["heim_verein_id"] == verein_id
    return spiel | {"heimspiel": heim, "gegner": spiel["gast" if heim else "heim"]}


def naechste_spiele(verein_id: int, anzahl: int = 3) -> list[dict]:
    """Die nächsten Gegner eines Vereins (UI-09)."""
    zeilen = get_supabase().table("spiel").select(SPIEL_FELDER).eq("status", "geplant") \
        .gt("anpfiff", datetime.now(timezone.utc).isoformat()) \
        .or_(f"heim_verein_id.eq.{int(verein_id)},gast_verein_id.eq.{int(verein_id)}") \
        .order("anpfiff").limit(anzahl).execute().data
    return [_aus_sicht(z, verein_id) for z in zeilen]
