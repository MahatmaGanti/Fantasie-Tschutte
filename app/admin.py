"""Admin-Bereich (BEN-07, ADM-01, ADM-04, ADM-05).

Zugriff nur mit app_metadata.rolle = 'admin'. Die Seiten prüfen das serverseitig,
die Datenbank zusätzlich per RLS (ist_admin()).
"""

import csv
import io

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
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


def datei_text(roh: bytes) -> str:
    """Excel speichert CSV je nach Auswahl als UTF-8 oder Windows-1252."""
    try:
        return roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        return roh.decode("cp1252", errors="replace")


def preise_lesen(text: str) -> tuple[list[tuple[int, float]], list[str], list[int]]:
    """(Preise, Fehler, Spieler mit leerem Preis) aus einer CSV mit Komma oder Semikolon.

    Mit Kopfzeile zählen die Spalten «sportmonks_id» und «Preis», weitere Spalten stören nicht.
    Ohne Kopfzeile sind es die ersten beiden Spalten. Leere Preise kommen separat zurück.
    """
    zeilen, fehler, leer, gesehen = [], [], [], set()
    dialekt = ";" if text.count(";") >= text.count(",") else ","
    sp_id, sp_preis = 0, 1
    for nr, z in enumerate(csv.reader(io.StringIO(text), delimiter=dialekt), start=1):
        if not "".join(z).strip():
            continue
        if nr == 1 and not z[0].strip().isdigit():
            kopf = [k.strip().lower() for k in z]
            if "sportmonks_id" not in kopf or "preis" not in kopf:
                return [], ["Die Kopfzeile braucht die Spalten sportmonks_id und Preis."], []
            sp_id, sp_preis = kopf.index("sportmonks_id"), kopf.index("preis")
            continue
        try:
            if not z[sp_preis].strip():
                leer.append(int(z[sp_id].strip()))
                continue
            sm_id, preis = int(z[sp_id].strip()), float(z[sp_preis].strip().replace(",", "."))
        except (ValueError, IndexError):
            fehler.append(f"Zeile {nr}: «{dialekt.join(z)}» ist nicht lesbar.")
            continue
        if not 3.5 <= preis <= 20 or round(preis, 1) != preis:
            fehler.append(f"Zeile {nr}: Preis {preis} muss zwischen 3.5 und 20 liegen, mit höchstens einer Nachkommastelle.")
            continue
        if sm_id in gesehen:
            fehler.append(f"Zeile {nr}: Spieler {sm_id} steht doppelt in der Datei.")
            continue
        gesehen.add(sm_id)
        zeilen.append((sm_id, preis))
    return zeilen, fehler, leer


def _spieler_seiten(felder: str) -> list[dict]:
    """Alle Spieler; Supabase liefert höchstens 1000 Zeilen pro Abfrage."""
    alle, ab = [], 0
    while True:
        teil = get_supabase().table("spieler").select(felder).order("id").range(ab, ab + 999).execute().data
        alle += teil
        if len(teil) < 1000:
            return alle
        ab += 1000


@bp.get("/preise/vorlage.csv")
@daten.admin_noetig
def preise_vorlage():
    """Alle aktiven Spieler mit leerem Preisfeld, zum Ausfüllen in Excel."""
    spieler = [s for s in _spieler_seiten("sportmonks_id,anzeigename,position,aktiv,verein(name)")
               if s["aktiv"] and s["sportmonks_id"]]
    reihenfolge = ["TH", "VE", "MF", "ST"]
    spieler.sort(key=lambda s: (s["verein"]["name"], reihenfolge.index(s["position"]), s["anzeigename"]))
    aus = io.StringIO()
    w = csv.writer(aus, delimiter=";", lineterminator="\r\n")
    w.writerow(["sportmonks_id", "Spieler", "Verein", "Position", "Preis"])
    w.writerows([s["sportmonks_id"], s["anzeigename"], s["verein"]["name"], s["position"], ""] for s in spieler)
    return Response("\ufeff" + aus.getvalue(), mimetype="text/csv",      # BOM, damit Excel die Umlaute erkennt
                    headers={"Content-Disposition": "attachment; filename=spielerpreise.csv"})


@bp.route("/preise", methods=["GET", "POST"])
@daten.admin_noetig
def preise():
    vorschau, fehler, hinweise, text = None, [], [], ""
    entfernen = request.form.get("leere") == "entfernen"
    if request.method == "POST":
        datei = request.files.get("datei")
        text = datei_text(datei.read()) if datei and datei.filename else request.form.get("text", "")
        zeilen, fehler, leer = preise_lesen(text)
        if leer and entfernen:
            hinweise.append(f"{len(leer)} Spieler ohne Preis sind danach nicht mehr kaufbar. Wer sie schon im Kader hat, behält sie.")
        elif leer:
            hinweise.append(f"{len(leer)} Zeilen ohne Preis werden übersprungen. Diese Spieler behalten ihren bisherigen Preis.")
        bekannt = {s["sportmonks_id"]: s for s in _spieler_seiten("id,sportmonks_id,anzeigename,preis,verein(name)")} if zeilen or leer else {}
        if fremd := [str(i) for i, _ in zeilen if i not in bekannt]:
            hinweise.append(f"Noch nicht importiert und darum übersprungen: {', '.join(fremd)}.")
        vorschau = [{"id": s["id"], "name": s["anzeigename"], "verein": s["verein"]["name"], "alt": s["preis"], "neu": preis}
                    for sm_id, preis in zeilen if (s := bekannt.get(sm_id))]
        if entfernen:
            vorschau += [{"id": s["id"], "name": s["anzeigename"], "verein": s["verein"]["name"], "alt": s["preis"], "neu": None}
                         for sm_id in leer if (s := bekannt.get(sm_id))]
        if request.form.get("aktion") == "uebernehmen" and not fehler:
            pro_preis: dict[float | None, list[int]] = {}         # ein Aufruf pro Preis statt pro Spieler
            for v in vorschau:
                pro_preis.setdefault(v["neu"], []).append(v["id"])
            for preis, ids in pro_preis.items():
                get_supabase().table("spieler").update({"preis": preis}).in_("id", ids).execute()
            flash(f"{len(vorschau)} Preise übernommen.", "info")
            return redirect(url_for("admin.preise"))
    return render_template("admin/preise.html", vorschau=vorschau, fehler=fehler, hinweise=hinweise, text=text)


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
