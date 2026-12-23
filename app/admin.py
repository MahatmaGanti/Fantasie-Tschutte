"""Admin-Bereich (BEN-07, ADM-01, ADM-04, ADM-05).

Zugriff nur mit app_metadata.rolle = 'admin'. Die Seiten prüfen das serverseitig,
die Datenbank zusätzlich per RLS (ist_admin()).
"""

import csv
import io

from flask import Blueprint, flash, redirect, render_template, request, url_for
from postgrest.exceptions import APIError

from . import daten
from .supabase_client import get_supabase

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@daten.admin_noetig
def index():
    db = get_supabase()
    ohne = db.table("spieler").select("id", count="exact").is_("preis", "null").eq("aktiv", True).execute()
    laeufe = db.table("import_lauf").select("*").order("gestartet_am", desc=True).limit(10).execute().data
    return render_template("admin/index.html", runde=daten.naechste_runde(), ohne_preis=ohne.count or 0,
                           laeufe=laeufe)


def preise_lesen(text: str) -> tuple[list[tuple[int, float]], list[str]]:
    """CSV mit den Spalten sportmonks_id;preis (Komma oder Semikolon, Kopfzeile optional)."""
    zeilen, fehler = [], []
    dialekt = ";" if text.count(";") >= text.count(",") else ","
    for nr, z in enumerate(csv.reader(io.StringIO(text), delimiter=dialekt), start=1):
        if not z or not "".join(z).strip():
            continue
        if nr == 1 and not z[0].strip().isdigit():
            continue                                   # Kopfzeile
        try:
            sm_id, preis = int(z[0].strip()), float(z[1].strip().replace(",", "."))
        except (ValueError, IndexError):
            fehler.append(f"Zeile {nr}: «{';'.join(z)}» ist nicht lesbar.")
            continue
        if preis < 3.5 or preis > 20 or round(preis * 10) != preis * 10:
            fehler.append(f"Zeile {nr}: Preis {preis} muss zwischen 3.5 und 20 liegen, mit höchstens einer Nachkommastelle.")
            continue
        zeilen.append((sm_id, preis))
    return zeilen, fehler


@bp.route("/preise", methods=["GET", "POST"])
@daten.admin_noetig
def preise():
    vorschau, fehler, text = None, [], ""
    if request.method == "POST":
        datei = request.files.get("datei")
        text = datei.read().decode("utf-8-sig") if datei and datei.filename else request.form.get("text", "")
        zeilen, fehler = preise_lesen(text)
        db = get_supabase()
        ids = [z[0] for z in zeilen]
        bekannt = {s["sportmonks_id"]: s for s in db.table("v_spieler_liste").select("*").execute().data} if ids else {}
        sm = {s["sportmonks_id"]: s for s in db.table("spieler").select("id,sportmonks_id").in_("sportmonks_id", ids).execute().data} if ids else {}
        vorschau = []
        for sm_id, preis in zeilen:
            s = sm.get(sm_id)
            if not s:
                fehler.append(f"Spieler {sm_id} gibt es nicht.")
                continue
            info = next((b for b in bekannt.values() if b["id"] == s["id"]), {})
            vorschau.append({"id": s["id"], "name": info.get("anzeigename"), "verein": info.get("verein"),
                             "alt": info.get("preis"), "neu": preis})
        if request.form.get("aktion") == "uebernehmen" and not fehler:
            for v in vorschau:
                db.table("spieler").update({"preis": v["neu"]}).eq("id", v["id"]).execute()
            flash(f"{len(vorschau)} Preise übernommen.", "info")
            return redirect(url_for("admin.preise"))
    return render_template("admin/preise.html", vorschau=vorschau, fehler=fehler, text=text)


@bp.route("/spieler-ohne-preis", methods=["GET", "POST"])
@daten.admin_noetig
def ohne_preis():
    db = get_supabase()
    if request.method == "POST":
        try:
            preis = float(request.form["preis"].replace(",", "."))
            db.table("spieler").update({"preis": preis}).eq("id", int(request.form["id"])).execute()
        except (ValueError, APIError):
            flash("Der Preis muss mindestens 3.5 sein.", "error")
        return redirect(url_for("admin.ohne_preis"))
    spieler = db.table("spieler").select("id,anzeigename,position,erfasst_am,sportmonks_id,verein(name)") \
        .is_("preis", "null").eq("aktiv", True).order("erfasst_am", desc=True).execute().data
    return render_template("admin/ohne_preis.html", spieler=spieler)
