"""Spielplan einer Runde (INF-03), Zeiten in Europe/Zurich."""

from flask import Blueprint, abort, render_template

from . import daten

bp = Blueprint("spielplan", __name__, url_prefix="/spielplan")


@bp.route("/")
@bp.route("/<int:nr>")
def index(nr: int | None = None):
    runden = daten.runden()
    if not runden:
        abort(404)
    if nr is None:
        offen = daten.naechste_runde()
        nr = offen["nummer"] if offen else runden[-1]["nummer"]
    runde = next((r for r in runden if r["nummer"] == nr), None)
    if runde is None:
        abort(404)
    return render_template("spielplan/index.html", runden=runden, runde=runde, spiele=daten.spiele(runde["id"]))
