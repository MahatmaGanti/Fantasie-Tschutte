"""Team erstellen und Mein Team (BEN-05, UI-01, UI-03, UI-15)."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from postgrest.exceptions import APIError

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("team", __name__, url_prefix="/team")


@bp.route("/erstellen", methods=["GET", "POST"])
@daten.login_noetig
def erstellen():
    user = current_user()
    if daten.eigenes_team(user.id):
        return redirect(url_for("transfers.index"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not 3 <= len(name) <= 30:
            flash("Der Teamname braucht 3 bis 30 Zeichen.", "error")
        else:
            try:
                get_supabase().table("team").insert({"id": user.id, "name": name}).execute()
            except APIError as e:
                meldung = "Diesen Teamnamen gibt es schon." if e.code == "23505" else e.message
                flash(meldung, "error")
            else:
                flash(f"Willkommen, {name}! Stell jetzt dein Kader mit 15 Spielern zusammen.", "info")
                return redirect(url_for("transfers.index"))
    return render_template("team/erstellen.html", user=user)


@bp.route("/")
@daten.login_noetig
def index():
    user = current_user()
    team = daten.eigenes_team(user.id)
    if not team:
        return redirect(url_for("team.erstellen"))
    runde = daten.naechste_runde()
    eintraege, _ = daten.kader(user.id, runde and runde["id"])
    if not eintraege:
        return redirect(url_for("transfers.index"))
    startelf = [e for e in eintraege if e["platz"] <= 11]
    reihen = {p: [e for e in startelf if e["spieler"].get("position") == p] for p in ("TH", "VE", "MF", "ST")}
    bank = [e for e in eintraege if e["platz"] > 11]
    formation = "-".join(str(len(reihen[p])) for p in ("VE", "MF", "ST"))
    wert = sum(float(e["kaufpreis"]) for e in eintraege)
    return render_template("team/index.html", user=user, team=team, runde=runde, reihen=reihen,
                           bank=bank, formation=formation, kaderwert=wert)
