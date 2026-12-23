"""Spielerliste mit Filter und Sortierung und Spieler-Popup (KAD-01, INF-04, UI-09 bis UI-12, UI-17)."""

from flask import Blueprint, abort, render_template, request

from . import daten
from .supabase_client import current_user, get_supabase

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
            grenzen = [g for g in (daten.zahl(budget, float), daten.zahl(f["max_preis"], float)) if g is not None]
            f["max_preis"] = min(grenzen) if grenzen else None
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


@bp.route("/<int:spieler_id>")
def detail(spieler_id: int):
    """Preis, Punkte pro Runde, nächste 3 Gegner. Als Popup-Ausschnitt oder als eigene Seite."""
    db = get_supabase()
    rows = db.table("v_spieler_liste").select("*").eq("id", spieler_id).execute().data
    if not rows:
        abort(404)
    s = rows[0]
    statistik = db.table("spieler_statistik").select(
        "punkte,punkte_detail,minuten,tore,assists,stand,verein_id,"
        "spiel!inner(heim_verein_id,anpfiff,spielrunde!inner(nummer,saison!inner(aktiv)),"
        "heim:verein!spiel_heim_verein_id_fkey(kuerzel),gast:verein!spiel_gast_verein_id_fkey(kuerzel))"
    ).eq("spieler_id", spieler_id).eq("spiel.spielrunde.saison.aktiv", True).execute().data
    runden = sorted(({
        "nummer": z["spiel"]["spielrunde"]["nummer"], "punkte": z["punkte"], "minuten": z["minuten"],
        "tore": z["tore"], "assists": z["assists"], "stand": z["stand"],
        "heim": z["spiel"]["heim_verein_id"] == z["verein_id"],
        "gegner": z["spiel"]["gast" if z["spiel"]["heim_verein_id"] == z["verein_id"] else "heim"]["kuerzel"],
    } for z in statistik), key=lambda r: -r["nummer"])
    vorlage = "spieler/_popup.html" if request.args.get("popup") else "spieler/detail.html"
    return render_template(vorlage, s=s, runden=runden, gegner=daten.naechste_spiele(s["verein_id"]))
