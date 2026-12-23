"""Team erstellen, Mein Team mit Aufstellung, Captain und Chips
(BEN-05, AUF-01 bis AUF-07, CHP-01 bis CHP-06, UI-01, UI-03 bis UI-08, UI-15, UI-18)."""

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from postgrest.exceptions import APIError

from fantasy import regeln

from . import daten
from .supabase_client import current_user, get_supabase

bp = Blueprint("team", __name__, url_prefix="/team")


def teamname_fehler(name: str) -> str | None:
    if not 3 <= len(name) <= 30:
        return "Der Teamname braucht 3 bis 30 Zeichen."
    return None


@bp.route("/erstellen", methods=["GET", "POST"])
@daten.login_noetig
def erstellen():
    user = current_user()
    if daten.eigenes_team(user.id):
        return redirect(url_for("transfers.index"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if fehler := teamname_fehler(name):
            flash(fehler, "error")
        else:
            try:
                get_supabase().table("team").insert({"id": user.id, "name": name}).execute()
            except APIError as e:
                flash("Diesen Teamnamen gibt es schon." if e.code == "23505" else e.message, "error")
            else:
                flash(f"Willkommen, {name}! Stell jetzt dein Kader mit 15 Spielern zusammen.", "info")
                return redirect(url_for("transfers.index"))
    return render_template("team/erstellen.html")


def _karte(e: dict) -> dict:
    s = e["spieler"]
    c1, c2 = daten.farben(s.get("verein_kuerzel"))
    gegner = f'{s["gegner_kuerzel"]} ({"H" if s.get("heim") else "A"})' if s.get("gegner_kuerzel") else "–"
    return {"id": s["id"], "name": s["anzeigename"], "pos": s["position"], "c1": c1, "c2": c2,
            "gegner": gegner, "ausfall": s.get("ausfall"), "platz": e["platz"],
            "captain": e["ist_captain"], "vize": e["ist_vize"], "preis": float(e["kaufpreis"]),
            "saisonpunkte": s["saisonpunkte"]}


@bp.route("/")
@daten.login_noetig
def index():
    user = current_user()
    team = daten.eigenes_team(user.id)
    if not team:
        return redirect(url_for("team.erstellen"))
    runde = daten.naechste_runde()
    gesperrt = daten.gesperrte_runden()
    letzte = gesperrt[-1] if gesperrt else None
    if letzte:
        # Hat das Team in der letzten Runde mitgespielt?
        dabei = get_supabase().table("team_runde").select("punkte").eq("team_id", user.id) \
            .eq("spielrunde_id", letzte["id"]).execute().data
        letzte = letzte if dabei else None
    if letzte and daten.runde_laeuft(letzte) and request.args.get("ansicht") != "aufstellung":
        # Während der Runde zeigt «Mein Team» zuerst die laufenden Punkte (UI-15)
        return redirect(url_for("punkte.eigene", nr=letzte["nummer"]))
    eintraege, rid = daten.kader(user.id, runde and runde["id"])
    if not eintraege:
        if not runde:
            return render_template("team/keine_runde.html", team=team)
        return redirect(url_for("transfers.index"))
    db = get_supabase()
    try:
        chips = db.table("chip_einsatz").select("*").eq("team_id", user.id).execute().data
    except APIError:
        chips = []
    aktiv = next((c for c in chips if runde and c["spielrunde_id"] == runde["id"]), None)
    frei = regeln.verfuegbare_chips(chips, runde["chip_haelfte"]) if runde else {}
    wert = sum(float(e["kaufpreis"]) for e in eintraege)
    return render_template("team/index.html", team=team, runde=runde, karten=[_karte(e) for e in eintraege],
                           kaderwert=wert, chips=regeln.CHIPS, frei=frei, aktiver_chip=aktiv,
                           erste_runde=bool(runde) and team["erste_runde_id"] in (None, runde["id"]),
                           bearbeitbar=runde is not None, letzte=letzte)


@bp.post("/aufstellung")
@daten.login_noetig
def aufstellung():
    runde = daten.naechste_runde()
    if not runde:
        return jsonify(ok=False, fehler="Die Deadline ist vorbei, Änderungen sind gesperrt."), 400
    d = request.get_json(silent=True) or {}
    try:
        plaetze = [int(x) for x in d.get("plaetze", [])]
        captain, vize = int(d.get("captain") or 0) or None, int(d.get("vize") or 0) or None
    except (TypeError, ValueError):
        return jsonify(ok=False, fehler="Ungültige Aufstellung."), 400
    pos = {s["id"]: s["position"] for s in get_supabase().table("spieler").select("id,position")
           .in_("id", plaetze).execute().data} if plaetze else {}
    elf = [{"id": i, "position": pos.get(i)} for i in plaetze[:11]]
    bank = [{"id": i, "position": pos.get(i)} for i in plaetze[11:]]
    if fehler := regeln.aufstellung_fehler(elf, bank, captain, vize):
        return jsonify(ok=False, fehler=" ".join(fehler)), 400
    try:
        get_supabase().rpc("aufstellung_speichern", {"p_runde": runde["id"], "p_plaetze": plaetze,
                                                     "p_captain": captain, "p_vize": vize}).execute()
    except APIError as e:
        return jsonify(ok=False, fehler=e.message), 400
    return jsonify(ok=True)


@bp.post("/chip")
@daten.login_noetig
def chip_setzen():
    runde = daten.naechste_runde()
    chip = request.form.get("chip")
    if not runde or chip not in regeln.CHIPS:
        flash("Dieser Chip kann jetzt nicht aktiviert werden.", "error")
        return redirect(url_for("team.index", ansicht="aufstellung"))
    try:
        get_supabase().rpc("chip_setzen", {"p_runde": runde["id"], "p_chip": chip}).execute()
    except APIError as e:
        flash(e.message, "error")
    else:
        flash(f"{regeln.CHIPS[chip]} ist für Runde {runde['nummer']} aktiv. Bis zur Deadline kannst du ihn zurücknehmen.", "info")
    return redirect(url_for("team.index", ansicht="aufstellung"))


@bp.post("/chip/entfernen")
@daten.login_noetig
def chip_entfernen():
    runde = daten.naechste_runde()
    if runde:
        try:
            get_supabase().rpc("chip_entfernen", {"p_runde": runde["id"]}).execute()
        except APIError as e:
            flash(e.message, "error")
        else:
            flash("Chip zurückgenommen.", "info")
    return redirect(url_for("team.index", ansicht="aufstellung"))
