"""Gesamtrangliste (LIG-01, LIG-04). Nur mit Login (Entscheid 20.12.2026)."""

from flask import Blueprint, render_template, request

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("ranglisten", __name__, url_prefix="/ranglisten")


PRO_SEITE = 100


@bp.route("/")
@daten.login_noetig
def index():
    # Rang und Gleichstandsregel (tieferer Kaderwert, dann jüngerer Altersschnitt) rechnet die View
    seite = max(1, daten.zahl(request.args.get("seite")) or 1)
    start = (seite - 1) * PRO_SEITE
    zeilen = get_supabase().table("v_rangliste_gesamt").select("*").order("rang").order("teamname") \
        .range(start, start + PRO_SEITE).execute().data
    gesperrt = daten.gesperrte_runden()
    return render_template("ranglisten/index.html", zeilen=zeilen[:PRO_SEITE], eigene_id=current_user().id,
                           seite=seite, weitere=len(zeilen) > PRO_SEITE, letzte=gesperrt[-1] if gesperrt else None)
