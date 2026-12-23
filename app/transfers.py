"""Kader erstellen und Transfers (KAD-01 bis KAD-05, TRA-01 bis TRA-05, UI-02, UI-13)."""

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from postgrest.exceptions import APIError

from fantasy import regeln

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("transfers", __name__, url_prefix="/transfers")


def _als_karte(s: dict, kaufpreis=None) -> dict:
    """Spielerdaten, die spielfeld.js braucht. Kaderspieler zählen zum Kaufpreis (TRA-05)."""
    c1, c2 = daten.farben(s.get("verein_kuerzel"))
    return {"id": s["id"], "name": s["anzeigename"], "pos": s["position"],
            "preis": float(kaufpreis if kaufpreis is not None else s["preis"]),
            "verein": s["verein_id"], "kuerzel": s["verein_kuerzel"], "c1": c1, "c2": c2,
            "gegner": (s.get("gegner_kuerzel") or "") + (" (H)" if s.get("heim") else " (A)" if s.get("gegner_kuerzel") else "")}


@bp.route("/")
@daten.login_noetig
def index():
    user = current_user()
    team = daten.eigenes_team(user.id)
    if not team:
        return redirect(url_for("team.erstellen"))
    runde = daten.naechste_runde()
    if not runde:
        flash("Zurzeit ist keine Spielrunde offen. Transfers sind wieder möglich, sobald die nächste Runde angesetzt ist.", "info")
        return redirect(url_for("team.index"))
    eintraege, rid = daten.kader(user.id, runde["id"])
    kader = [_als_karte(e["spieler"], e["kaufpreis"]) for e in eintraege if e["spieler"]]
    info = None
    if rid == runde["id"]:
        try:
            rows = get_supabase().table("team_runde").select("*").eq("team_id", user.id) \
                .eq("spielrunde_id", rid).execute().data
        except APIError:
            rows = []
        info = rows[0] if rows else None
    f = {"position": None, "verein_id": None, "max_preis": None, "suche": None, "sort": "preis"}
    return render_template("transfers/index.html", team=team, runde=runde, kader=kader, info=info,
                           spieler=daten.spielerliste(**f), f=f, vereine=daten.vereine(),
                           erster_kader=not kader)


@bp.post("/bestaetigen")
@daten.login_noetig
def bestaetigen():
    user = current_user()
    runde = daten.naechste_runde()
    if not runde:
        return jsonify(ok=False, fehler="Zurzeit ist keine Spielrunde offen."), 400
    try:
        ids = [int(x) for x in (request.get_json(silent=True) or {}).get("spieler", [])]
    except (TypeError, ValueError):
        return jsonify(ok=False, fehler="Ungültige Auswahl."), 400

    # Klare Meldung vorab (KAD-05). Verbindlich prüft danach die Datenbank.
    db = get_supabase()
    spieler = db.table("v_spieler_liste").select("*").in_("id", ids).execute().data if ids else []
    eintraege, _ = daten.kader(user.id, runde["id"])
    alt = {e["spieler_id"]: float(e["kaufpreis"]) for e in eintraege}
    pruef = [{"id": s["id"], "position": s["position"], "verein_id": s["verein_id"], "verein": s["verein"],
              "anzeigename": s["anzeigename"], "aktiv": s["aktiv"],
              "preis": alt.get(s["id"], s["preis"])} for s in spieler]
    if len(pruef) < len(ids):
        pruef += [{"id": i, "position": "?", "verein_id": None, "preis": 0} for i in ids if i not in {s["id"] for s in spieler}]
    fehler = regeln.kader_fehler(pruef, neu_ids=set(ids) - set(alt))
    if fehler:
        return jsonify(ok=False, fehler=" ".join(fehler)), 400

    try:
        res = db.rpc("kader_speichern", {"p_runde": runde["id"], "p_spieler": ids}).execute()
    except APIError as e:
        return jsonify(ok=False, fehler=e.message), 400
    return jsonify(ok=True, ergebnis=res.data)
