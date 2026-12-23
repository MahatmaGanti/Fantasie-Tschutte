"""Gesamtrangliste (LIG-01, LIG-04). Nur mit Login (Entscheid 20.12.2026)."""

from flask import Blueprint, render_template

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("ranglisten", __name__, url_prefix="/ranglisten")


@bp.route("/")
@daten.login_noetig
def index():
    # Rang und Gleichstandsregel (tieferer Kaderwert, dann jüngerer Altersschnitt) rechnet die View
    zeilen = get_supabase().table("v_rangliste_gesamt").select("*").order("rang").order("teamname") \
        .execute().data
    return render_template("ranglisten/index.html", zeilen=zeilen, eigene_id=current_user().id)
