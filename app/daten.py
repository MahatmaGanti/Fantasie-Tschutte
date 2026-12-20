"""Lesezugriffe der Web-App auf Supabase (mit den Rechten des Besuchers, RLS gilt)."""

from __future__ import annotations

from functools import wraps

from flask import abort, flash, redirect, request, url_for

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


def login_noetig(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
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


def naechste_runde() -> dict | None:
    rows = get_supabase().table("v_naechste_runde").select("*").execute().data
    return rows[0] if rows else None


def vereine() -> list[dict]:
    return get_supabase().table("verein").select("id,name,kuerzel").order("name").execute().data


def eigenes_team(user_id: str) -> dict | None:
    rows = get_supabase().table("team").select("*").eq("id", user_id).execute().data
    return rows[0] if rows else None


SORTIERUNG = {
    "preis": ("preis", True), "preis_auf": ("preis", False),
    "punkte": ("saisonpunkte", True), "punkte_auf": ("saisonpunkte", False),
    "name": ("anzeigename", False),
}


def spielerliste(position=None, verein_id=None, max_preis=None, suche=None, sort="preis",
                 limit=400) -> list[dict]:
    q = get_supabase().table("v_spieler_liste").select("*").eq("aktiv", True).not_.is_("preis", "null")
    if position in KADER_SOLL:
        q = q.eq("position", position)
    if verein_id:
        q = q.eq("verein_id", int(verein_id))
    if max_preis:
        q = q.lte("preis", float(max_preis))
    if suche:
        q = q.ilike("anzeigename", f"%{suche.strip()}%")
    spalte, absteigend = SORTIERUNG.get(sort, SORTIERUNG["preis"])
    q = q.order(spalte, desc=absteigend).order("anzeigename")
    return q.limit(limit).execute().data


def restbudget(user_id: str) -> float | None:
    rows = get_supabase().table("v_team_budget").select("restbudget").eq("team_id", user_id).execute().data
    return float(rows[0]["restbudget"]) if rows else None


def kader(team_id: str, runde_id: int | None) -> tuple[list[dict], int | None]:
    """Kader der Runde, sonst das neuste vorhandene (Job hat die Runde noch nicht angelegt)."""
    db = get_supabase()
    q = db.table("kader_eintrag").select("spielrunde_id").eq("team_id", team_id)
    runden = {r["spielrunde_id"] for r in q.execute().data}
    if not runden:
        return [], None
    rid = runde_id if runde_id in runden else max(runden)
    eintraege = db.table("kader_eintrag").select("*").eq("team_id", team_id).eq("spielrunde_id", rid) \
        .order("platz").execute().data
    ids = [e["spieler_id"] for e in eintraege]
    info = {s["id"]: s for s in db.table("v_spieler_liste").select("*").in_("id", ids).execute().data}
    return [e | {"spieler": info.get(e["spieler_id"], {})} for e in eintraege], rid
