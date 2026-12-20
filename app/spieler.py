"""Spielerliste mit Filter und Sortierung (KAD-01, UI-10 bis UI-12, UI-17)."""

from flask import Blueprint, render_template, request

from . import daten
from .supabase_client import current_user

bp = Blueprint("spieler", __name__, url_prefix="/spieler")


def _filter():
    a = request.args
    f = {"position": a.get("position") or None, "verein_id": a.get("verein") or None,
         "max_preis": a.get("max_preis") or None, "suche": a.get("q") or None,
         "sort": a.get("sort") or "preis"}
    bezahlbar = a.get("bezahlbar") == "1"
    if bezahlbar:
        # Auf der Transfer-Seite schickt das Spielfeld das aktuelle Restbudget mit,
        # sonst gilt das gespeicherte Restbudget des eigenen Teams (UI-12).
        budget = a.get("budget")
        if budget is None and current_user():
            budget = daten.restbudget(current_user().id)
        if budget is not None:
            grenze = float(budget)
            f["max_preis"] = min(grenze, float(f["max_preis"])) if f["max_preis"] else grenze
    return f, bezahlbar


@bp.route("/")
def liste():
    f, bezahlbar = _filter()
    return render_template("spieler/liste.html", spieler=daten.spielerliste(**f), f=f, bezahlbar=bezahlbar,
                           vereine=daten.vereine(), modus="ansicht")


@bp.route("/tabelle")
def tabelle():
    """HTMX-Ausschnitt: nur die Tabelle. modus=auswahl für die Transfer-Seite."""
    f, _ = _filter()
    return render_template("spieler/_tabelle.html", spieler=daten.spielerliste(**f), f=f,
                           modus=request.args.get("modus", "ansicht"))
