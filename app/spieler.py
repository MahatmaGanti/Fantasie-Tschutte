"""Spielerliste mit Filter und Sortierung (KAD-01, UI-10 bis UI-12, UI-17)."""

from flask import Blueprint, render_template, request

from . import daten

bp = Blueprint("spieler", __name__, url_prefix="/spieler")


def _filter():
    a = request.args
    return {"position": a.get("position") or None, "verein_id": a.get("verein") or None,
            "max_preis": a.get("max_preis") or None, "suche": a.get("q") or None,
            "sort": a.get("sort") or "preis"}


@bp.route("/")
def liste():
    f = _filter()
    return render_template("spieler/liste.html", spieler=daten.spielerliste(**f), f=f,
                           vereine=daten.vereine(), modus="ansicht")


@bp.route("/tabelle")
def tabelle():
    """HTMX-Ausschnitt: nur die Tabelle. modus=auswahl für die Transfer-Seite."""
    f = _filter()
    return render_template("spieler/_tabelle.html", spieler=daten.spielerliste(**f), f=f,
                           modus=request.args.get("modus", "ansicht"))
