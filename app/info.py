"""Öffentliche Info-Seiten: Regeln, Datenschutz, Impressum (INF-02, RB-06, RB-08, RB-09)."""

import os

import httpx
from flask import Blueprint, render_template
from postgrest.exceptions import APIError

from fantasy import punkte, regeln

from . import daten

bp = Blueprint("info", __name__)


@bp.route("/regeln")
def spielregeln():
    try:
        tabelle = daten.punkteregeln()              # gleiche Tabelle wie die Punkteberechnung (PKT-03)
    except (httpx.HTTPError, APIError):
        tabelle = punkte.STANDARD
    zeilen = [(aktion, name, {p: tabelle.get((aktion, p)) for p in regeln.KADER_SOLL})
              for aktion, name in punkte.AKTIONEN.items()]
    return render_template("info/regeln.html", zeilen=zeilen, erstes_set=regeln.LETZTE_RUNDE_ERSTES_SET)


def betreiber() -> dict:
    """Name, Adresse und Kontakt stehen in Umgebungsvariablen, nicht im öffentlichen Repository."""
    return {"name": os.environ.get("IMPRESSUM_NAME"), "adresse": os.environ.get("IMPRESSUM_ADRESSE"),
            "email": os.environ.get("IMPRESSUM_EMAIL")}


@bp.route("/datenschutz")
def datenschutz():
    return render_template("info/datenschutz.html", betreiber=betreiber())


@bp.route("/impressum")
def impressum():
    return render_template("info/impressum.html", betreiber=betreiber())
