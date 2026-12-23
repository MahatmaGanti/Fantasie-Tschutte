"""Punkte einer Runde nach der Deadline: eigenes Team und andere Manager (PKT-08, LIG-05, UI-15)."""

from flask import Blueprint, abort, redirect, render_template, url_for

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("punkte", __name__)


@bp.route("/punkte/")
@bp.route("/punkte/<int:nr>")
@daten.login_noetig
def eigene(nr: int | None = None):
    return _seite(current_user().id, nr, "punkte.eigene", {})


@bp.route("/manager/<uuid:team_id>/")
@bp.route("/manager/<uuid:team_id>/<int:nr>")
@daten.login_noetig
def manager(team_id, nr: int | None = None):
    return _seite(str(team_id), nr, "punkte.manager", {"team_id": team_id})


def _seite(team_id: str, nr: int | None, endpoint: str, args: dict):
    team = daten.eigenes_team(team_id)
    if not team:
        if endpoint == "punkte.eigene":
            return redirect(url_for("team.erstellen"))
        abort(404)
    db = get_supabase()
    # Alle Runden nach der Deadline, in denen das Team mitgespielt hat
    dabei = {z["spielrunde_id"]: z for z in db.table("team_runde").select("spielrunde_id,punkte")
             .eq("team_id", team_id).execute().data}
    runden = [r | {"punkte": dabei[r["id"]]["punkte"]} for r in daten.gesperrte_runden() if r["id"] in dabei]
    kopf = {"team": team, "runden": runden, "endpoint": endpoint, "args": args,
            "eigenes": team_id == current_user().id}
    if not runden and nr is None:
        return render_template("punkte/index.html", runde=None, stand=None, **kopf)
    runde = runden[-1] if nr is None else next((r for r in runden if r["nummer"] == nr), None)
    if runde is None:
        abort(404)
    stand = daten.rundenpunkte(team_id, runde)
    if stand is None:
        abort(404)
    alle = [z["punkte"] for z in db.table("team_runde").select("punkte").eq("spielrunde_id", runde["id"])
            .not_.is_("punkte", "null").limit(1000).execute().data]
    vergleich = {"schnitt": round(sum(alle) / len(alle)), "hoechste": max(alle)} if len(alle) > 1 else None
    return render_template("punkte/index.html", runde=runde, stand=stand, vergleich=vergleich,
                           laeuft=daten.runde_laeuft(runde), **kopf)
