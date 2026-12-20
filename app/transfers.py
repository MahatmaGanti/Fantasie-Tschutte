"""Kader erstellen und Transfers (KAD-01 bis KAD-05, TRA-01, UI-02, UI-13)."""

from flask import Blueprint, jsonify, redirect, render_template, request, url_for
from postgrest.exceptions import APIError

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("transfers", __name__, url_prefix="/transfers")


def _als_karte(s: dict, kaufpreis=None) -> dict:
    """Spielerdaten, die spielfeld.js braucht."""
    c1, c2 = daten.farben(s.get("verein_kuerzel"))
    return {"id": s["id"], "name": s["anzeigename"], "pos": s["position"],
            "preis": float(kaufpreis if kaufpreis is not None else s["preis"]),
            "verein": s["verein_id"], "kuerzel": s["verein_kuerzel"], "c1": c1, "c2": c2,
            "gegner": (s.get("gegner_kuerzel") or "") + (" (H)" if s.get("heim") else " (A)" if s.get("gegner_kuerzel") else "")}


@bp.route("/")
@daten.login_noetig
def index():
    user = current_user()
    team = daten.eigenes_team(user.id)
    if not team:
        return redirect(url_for("team.erstellen"))
    runde = daten.naechste_runde()
    eintraege, _ = daten.kader(user.id, runde and runde["id"])
    kader = [_als_karte(e["spieler"], e["kaufpreis"]) for e in eintraege if e["spieler"]]
    f = {"position": None, "verein_id": None, "max_preis": None, "suche": None, "sort": "preis"}
    return render_template("transfers/index.html", user=user, team=team, runde=runde, kader=kader,
                           spieler=daten.spielerliste(**f), f=f, vereine=daten.vereine(),
                           erster_kader=not kader)


@bp.post("/bestaetigen")
@daten.login_noetig
def bestaetigen():
    runde = daten.naechste_runde()
    if not runde:
        return jsonify(ok=False, fehler="Zurzeit ist keine Spielrunde offen."), 400
    ids = [int(x) for x in (request.get_json(silent=True) or {}).get("spieler", [])]
    try:
        res = get_supabase().rpc("kader_speichern", {"p_runde": runde["id"], "p_spieler": ids}).execute()
    except APIError as e:
        return jsonify(ok=False, fehler=e.message), 400
    return jsonify(ok=True, ergebnis=res.data)
