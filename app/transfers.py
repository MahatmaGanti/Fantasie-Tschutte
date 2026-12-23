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
            "ausfall": s.get("ausfall"),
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
    info = _runden_info(user.id, team, runde, rid)
    f = {"position": None, "verein_id": None, "max_preis": None, "suche": None, "sort": "preis"}
    return render_template("transfers/index.html", team=team, runde=runde, kader=kader, info=info,
                           spieler=daten.spielerliste(**f), f=f, vereine=daten.vereine(),
                           erster_kader=not kader)


def _runden_info(team_id: str, team: dict, runde: dict, kader_runde: int | None) -> dict:
    """Transferstand der offenen Runde: Gratis-Transfers, schon gespeicherte Transfers, Chip."""
    db = get_supabase()
    erste = team["erste_runde_id"] in (None, runde["id"])
    chip = None
    if kader_runde == runde["id"]:
        zeile = db.table("team_runde").select("gratis_transfers,chip_einsatz(chip)").eq("team_id", team_id) \
            .eq("spielrunde_id", runde["id"]).execute().data[0]
        gratis, chip = zeile["gratis_transfers"], daten._chip(zeile)
        transfers = db.table("transfer").select("spieler_raus_id,spieler_rein_id").eq("team_id", team_id) \
            .eq("spielrunde_id", runde["id"]).execute().data
    elif kader_runde is not None:
        # Die Runde ist noch nicht angelegt: gleiche Rechnung wie _runde_vorbereiten in der Datenbank (TRA-02)
        neuste = db.table("team_runde").select("gratis_transfers,transfer(kostenlos),spielrunde!inner(nummer)") \
            .eq("team_id", team_id).execute().data
        vor = max(neuste, key=lambda z: z["spielrunde"]["nummer"])
        gratis = regeln.gratis_transfers(vor["gratis_transfers"], sum(not t["kostenlos"] for t in vor["transfer"]))
        transfers = []
    else:
        gratis, transfers = 0, []
    return {"gratis": gratis, "unbegrenzt": erste or chip in ("wildcard", "free_hit"), "erste": erste,
            "chip": chip, "transfers": transfers}


def _auswahl_lesen() -> list[int] | None:
    try:
        ids = [int(x) for x in (request.get_json(silent=True) or {}).get("spieler", [])]
    except (TypeError, ValueError, AttributeError):
        return None
    return ids if len(ids) <= 15 else None


def _pruefen(user_id: str, runde: dict, ids: list[int]) -> tuple[list[str], dict[int, dict], dict[int, float], int | None]:
    """Kaderregeln mit klaren Meldungen (KAD-05). Verbindlich prüft danach die Datenbank."""
    db = get_supabase()
    eintraege, rid = daten.kader(user_id, runde["id"])
    alt = {e["spieler_id"]: float(e["kaufpreis"]) for e in eintraege}
    spieler = {e["spieler_id"]: e["spieler"] for e in eintraege}
    neu = [i for i in ids if i not in spieler]
    if neu:
        spieler |= {s["id"]: s for s in db.table("v_spieler_liste").select("*").in_("id", neu).execute().data}
    pruef = [{"id": i, "position": s.get("position", "?"), "verein_id": s.get("verein_id"), "verein": s.get("verein"),
              "anzeigename": s.get("anzeigename", "?"), "aktiv": s.get("aktiv", False),
              "preis": alt.get(i, s.get("preis"))} for i in ids for s in [spieler.get(i, {})]]
    return regeln.kader_fehler(pruef, neu_ids=set(ids) - set(alt)), spieler, alt, rid


@bp.post("/vorschau")
@daten.login_noetig
def vorschau():
    """Übersicht vor dem Speichern: Ab- und Zugänge, Restbudget, Gratis-Transfers, Abzug (UI-14, TRA-03)."""
    user, runde, ids = current_user(), daten.naechste_runde(), _auswahl_lesen()
    if not runde:
        return jsonify(ok=False, fehler="Zurzeit ist keine Spielrunde offen."), 400
    if ids is None:
        return jsonify(ok=False, fehler="Ungültige Auswahl."), 400
    fehler, spieler, alt, rid = _pruefen(user.id, runde, ids)
    if fehler:
        return jsonify(ok=False, fehler=" ".join(fehler)), 400
    info = _runden_info(user.id, daten.eigenes_team(user.id), runde, rid)
    kosten = regeln.transferkosten(set(alt), set(ids), info["transfers"], info["gratis"], info["unbegrenzt"])
    rang = list(regeln.KADER_SOLL).index
    raus = sorted((spieler[i] | {"preis": alt[i]} for i in alt if i not in ids), key=lambda s: rang(s["position"]))
    rein = sorted((spieler[i] for i in ids if i not in alt), key=lambda s: rang(s["position"]))
    wert = sum(alt.get(i, float(spieler[i]["preis"] or 0)) for i in ids)
    return jsonify(ok=True, html=render_template(
        "transfers/_vorschau.html", paare=list(zip(raus, rein)) if alt else [], neu=rein if not alt else [],
        rest=regeln.BUDGET - wert, info=info, kosten=kosten, runde=runde))


@bp.post("/bestaetigen")
@daten.login_noetig
def bestaetigen():
    user, runde, ids = current_user(), daten.naechste_runde(), _auswahl_lesen()
    if not runde:
        return jsonify(ok=False, fehler="Zurzeit ist keine Spielrunde offen."), 400
    if ids is None:
        return jsonify(ok=False, fehler="Ungültige Auswahl."), 400
    if fehler := _pruefen(user.id, runde, ids)[0]:
        return jsonify(ok=False, fehler=" ".join(fehler)), 400
    try:
        res = get_supabase().rpc("kader_speichern", {"p_runde": runde["id"], "p_spieler": ids}).execute()
    except APIError as e:
        return jsonify(ok=False, fehler=e.message), 400
    return jsonify(ok=True, ergebnis=res.data)
