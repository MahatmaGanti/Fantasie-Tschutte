"""Konto: Teamname ändern, Konto löschen (BEN-05, BEN-06)."""

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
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


@bp.post("/loeschen")
@daten.login_noetig
def loeschen():
    """Löscht Login, Team und alle Daten endgültig. Bestätigt wird mit dem Wort LÖSCHEN."""
    if request.form.get("bestaetigung", "").strip().upper() != "LÖSCHEN":
        flash("Zum Löschen musst du das Wort LÖSCHEN eintippen. Es wurde nichts gelöscht.", "error")
        return redirect(url_for("konto.index"))
    try:
        get_supabase().rpc("konto_loeschen", {}).execute()
    except APIError as e:
        # PGRST202: Die Datenbankfunktion fehlt noch (Migration nicht angewendet)
        flash("Das Löschen ist gerade nicht möglich. Bitte melde dich beim Betreiber (siehe Impressum)."
              if e.code == "PGRST202" else e.message, "error")
        return redirect(url_for("konto.index"))
    session.clear()
    g.pop("supabase", None)
    g.pop("user", None)
    flash("Dein Konto und alle Daten dazu sind gelöscht.", "info")
    return redirect(url_for("main.index"))
