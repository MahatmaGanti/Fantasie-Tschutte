"""Startseite: Vorstellung für Besucher, Übersicht für Manager (INF-01)."""

from flask import Blueprint, redirect, render_template, url_for

from . import daten
from .supabase_client import current_user

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    user = current_user()
    runde = daten.naechste_runde()
    if not user:
        return render_template("index.html", runde=runde)
    team = daten.eigenes_team(user.id)
    if not team:
        return redirect(url_for("team.erstellen"))
    kader, _ = daten.kader(user.id, runde and runde["id"])
    if not kader and runde:
        return redirect(url_for("transfers.index"))       # zuerst das Kader (FSL-52)
    gesperrt = daten.gesperrte_runden()
    return render_template(
        "start.html", team=team, runde=runde, rang=daten.rang(user.id),
        letzte=gesperrt[-1] if gesperrt else None,
        ausfaelle=[e["spieler"] for e in kader if e["spieler"].get("ausfall")],
        spiele=daten.spiele(runde["id"]) if runde else [])
