"""Konto: Teamname ändern (BEN-05)."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from postgrest.exceptions import APIError

from . import daten
from .supabase_client import current_user, get_supabase
from .team import teamname_fehler

bp = Blueprint("konto", __name__, url_prefix="/konto")


@bp.route("/", methods=["GET", "POST"])
@daten.login_noetig
def index():
    user = current_user()
    team = daten.eigenes_team(user.id)
    if request.method == "POST" and team:
        name = request.form.get("name", "").strip()
        if fehler := teamname_fehler(name):
            flash(fehler, "error")
        else:
            try:
                get_supabase().table("team").update({"name": name}).eq("id", user.id).execute()
            except APIError as e:
                flash("Diesen Teamnamen gibt es schon." if e.code == "23505" else e.message, "error")
            else:
                flash("Teamname gespeichert.", "info")
                return redirect(url_for("konto.index"))
    return render_template("konto/index.html", team=team)
