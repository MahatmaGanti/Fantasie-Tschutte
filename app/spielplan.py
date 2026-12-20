"""Spielplan einer Runde (INF-03), Zeiten in Europe/Zurich."""

from flask import Blueprint, abort, render_template

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("spielplan", __name__, url_prefix="/spielplan")


@bp.route("/")
@bp.route("/<int:nr>")
def index(nr: int | None = None):
    db = get_supabase()
    runden = db.table("spielrunde").select("id,nummer,deadline,status").order("nummer").execute().data
    if not runden:
        abort(404)
    if nr is None:
        offen = daten.naechste_runde()
        nr = offen["nummer"] if offen else runden[-1]["nummer"]
    runde = next((r for r in runden if r["nummer"] == nr), None)
    if runde is None:
        abort(404)
    spiele = db.table("spiel").select(
        "id,anpfiff,status,tore_heim,tore_gast,"
        "heim:verein!spiel_heim_verein_id_fkey(name,kuerzel),gast:verein!spiel_gast_verein_id_fkey(name,kuerzel)"
    ).eq("spielrunde_id", runde["id"]).order("anpfiff").execute().data
    return render_template("spielplan/index.html", user=current_user(), runden=runden, runde=runde,
                           spiele=spiele)
