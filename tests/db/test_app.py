"""Web-App und Auswertungs-Job gegen eine echte Datenbank mit PostgREST (tests/lokal/supabase_lokal.py).

Braucht TEST_DATABASE_URL und PostgREST (POSTGREST_BIN oder im PATH), sonst übersprungen.
"""

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from jobs import auswerten, importieren
from jobs.sportmonks import SportmonksFehler
from tests.lokal.supabase_lokal import PUBLISHABLE, SECRET, SupabaseLokal, postgrest_programm

from .conftest import BASE_URL, _url
from .test_regeln import kader_speichern

pytestmark = pytest.mark.skipif(not (BASE_URL and postgrest_programm()), reason="TEST_DATABASE_URL oder PostgREST fehlt")


@pytest.fixture
def lokal(db, welt, monkeypatch):
    db.als_postgres()
    for tabelle in ("verein", "spieler", "spiel", "spielrunde"):
        db.conn.execute(f"update {tabelle} set sportmonks_id = id + 1000")
    s = SupabaseLokal(_url("m2_test")).start()
    monkeypatch.setenv("SUPABASE_URL", s.url)
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", PUBLISHABLE)
    monkeypatch.setenv("FLASK_SECRET_KEY", "test")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield s
    s.stopp()


@pytest.fixture
def app(lokal):
    from app import create_app
    a = create_app()
    a.testing = True
    a.config["PROPAGATE_EXCEPTIONS"] = False
    return a


@pytest.fixture
def job_db(lokal):
    from supabase import create_client
    return create_client(lokal.url, SECRET)


def anmelden(app, lokal, email, **kw):
    uid = lokal.nutzer_anlegen(email, **kw)
    c = app.test_client()
    assert c.post("/auth/login", data={"email": email, "password": "Passwort1"}).status_code == 302
    return c, uid


def team_mit_kader(app, lokal, kader, email="anna@test.ch", name="Annas Elf"):
    c, uid = anmelden(app, lokal, email)
    c.post("/team/erstellen", data={"name": name})
    r = c.post("/transfers/bestaetigen", json={"spieler": kader})
    assert r.json["ok"], r.json
    return c, uid


def runde_starten(db, runde_id, vor="1 minute"):
    db.als_postgres()
    db.conn.execute(f"update spielrunde set deadline = now() - interval '{vor}' where id = %s", [runde_id])


def fixture(db, spiel_id, state=5, minuten=None, tore=None, weg=()):
    """Sportmonks-Antwort zu einem Spiel: alle Spieler beider Vereine mit 90 Minuten, ausser angegeben."""
    db.als_postgres()
    heim, gast, anpfiff = db.conn.execute("select heim_verein_id, gast_verein_id, anpfiff from spiel where id = %s",
                                          [spiel_id]).fetchone()
    lineups = []
    for sid, vid in db.zeilen("select id, verein_id from spieler where verein_id in (%s, %s)", [heim, gast]):
        if sid in weg:
            continue
        werte = {"MINUTES_PLAYED": (minuten or {}).get(sid, 90), "GOALS": (tore or {}).get(sid, 0), "GOALS_CONCEDED": 1}
        lineups.append({"player_id": sid + 1000, "team_id": vid + 1000, "type_id": 11, "position_id": 26, "player_name": f"S{sid}",
                        "details": [{"type": {"developer_name": k}, "data": {"value": v}} for k, v in werte.items()]})
    return {"id": spiel_id + 1000, "state_id": state, "starting_at": anpfiff.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "participants": [{"id": heim + 1000, "meta": {"location": "home"}}, {"id": gast + 1000, "meta": {"location": "away"}}],
            "scores": [{"description": "CURRENT", "score": {"goals": 1, "participant": p}} for p in ("home", "away")],
            "lineups": lineups}


class FakeSportmonks:
    def __init__(self, fixtures):
        self.fixtures, self.calls = fixtures, 0

    def spiele_mit_statistik(self, von, bis):
        self.calls += 1
        return self.fixtures


def spiele_der_runde(db, runde_id):
    db.als_postgres()
    return [z[0] for z in db.zeilen("select id from spiel where spielrunde_id = %s order by anpfiff", [runde_id])]


# Seiten -----------------------------------------------------------------------------------

def test_oeffentliche_seiten(app):
    c = app.test_client()
    for pfad in ("/", "/regeln", "/datenschutz", "/impressum", "/spieler/", "/spielplan/", "/spielplan/2", "/auth/login", "/gesund"):
        assert c.get(pfad).status_code == 200, pfad
    for pfad in ("/team/", "/transfers/", "/ranglisten/", "/punkte/", "/konto/"):
        assert c.get(pfad).status_code == 302, pfad
    assert c.get("/gibt-es-nicht").status_code == 404
    assert c.get("/spieler/999999").status_code == 404


def test_regelseite_zeigt_werte_aus_der_datenbank(app, db):
    db.als_postgres()
    db.conn.execute("update punkteregel set punkte = 9 where aktion = 'tor' and position = 'VE'")
    assert "+9" in app.test_client().get("/regeln").text


def test_unsinnige_filter_geben_keinen_fehler(app):
    c = app.test_client()
    for q in ("verein=abc", "max_preis=nan", "bezahlbar=1&budget=xyz", "sort=quatsch&position=XX", "q=%25%2C%28%29"):
        assert c.get("/spieler/tabelle?" + q).status_code == 200, q


def test_fremde_herkunft_wird_abgelehnt(app, lokal):
    c, _ = anmelden(app, lokal, "anna@test.ch")
    assert c.post("/team/erstellen", data={"name": "Böse"}, headers={"Origin": "https://boese.example"}).status_code == 403
    assert c.post("/team/erstellen", data={"name": "Böse"}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/team/erstellen", data={"name": "Gut gemacht"}, headers={"Origin": "http://localhost"}).status_code == 302


def test_datenbank_weg_gibt_freundliche_seite(app, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    monkeypatch.setattr("postgrest._sync.request_builder.get_retry_delay", lambda _: 0)
    r = app.test_client().get("/spieler/")
    assert r.status_code == 503 and "Datenbank antwortet gerade nicht" in r.text


def test_einstieg_fuehrt_zum_kader(app, lokal, standard_kader):
    c, _ = anmelden(app, lokal, "anna@test.ch")
    assert c.get("/").location == "/team/erstellen"
    c.post("/team/erstellen", data={"name": "Annas Elf"})
    assert c.get("/").location == "/transfers/"
    assert c.post("/transfers/bestaetigen", json={"spieler": standard_kader}).json["ok"]
    r = c.get("/")
    assert r.status_code == 200 and "Annas Elf" in r.text and "Runde 2" in r.text


def test_spieler_popup(app, welt):
    r = app.test_client().get(f"/spieler/{welt['spieler'][(0, 'ST')][0]}?popup=1")
    assert "5.0 Mio." in r.text and "V01 (H)" in r.text and "<html" not in r.text


def test_admin_nur_fuer_admins(app, lokal):
    c, _ = anmelden(app, lokal, "anna@test.ch")
    assert c.get("/admin/").status_code == 403
    a, _ = anmelden(app, lokal, "admin@test.ch", admin=True)
    assert a.get("/admin/").status_code == 200


# Transfers mit Übersicht (FSL-36) -------------------------------------------------------------

def test_vorschau_stimmt_mit_datenbank_ueberein(app, lokal, db, welt, standard_kader):
    c, uid = team_mit_kader(app, lokal, standard_kader)
    runde_starten(db, welt["runden"][2])
    # Runde 3 ist noch nicht angelegt: die Übersicht rechnet schon mit 1 Gratis-Transfer
    neu = list(standard_kader)
    neu[2], neu[3] = welt["spieler"][(8, "VE")][0], welt["spieler"][(9, "VE")][0]
    v = c.post("/transfers/vorschau", json={"spieler": neu})
    assert "−4" in v.json["html"]
    r = c.post("/transfers/bestaetigen", json={"spieler": neu})
    assert r.json["ergebnis"]["punkteabzug"] == 4 and r.json["ergebnis"]["gratis_transfers"] == 1
    # Einen zurückkaufen: wieder gratis
    neu[3] = standard_kader[3]
    assert "keiner" in c.post("/transfers/vorschau", json={"spieler": neu}).json["html"]
    assert c.post("/transfers/bestaetigen", json={"spieler": neu}).json["ergebnis"]["punkteabzug"] == 0


def test_kettentransfer_zaehlt_einmal(app, lokal, db, welt, standard_kader):
    c, uid = team_mit_kader(app, lokal, standard_kader)
    runde_starten(db, welt["runden"][2])
    a, x = standard_kader[2], standard_kader[3]
    b, y = welt["spieler"][(8, "VE")][0], welt["spieler"][(9, "VE")][0]
    k = [{a: b, x: y}.get(i, i) for i in standard_kader]
    assert c.post("/transfers/bestaetigen", json={"spieler": k}).json["ergebnis"]["transfers"] == 2
    k = [x if i == b else i for i in k]                     # X kommt zurück, nur A -> Y bleibt
    r = c.post("/transfers/bestaetigen", json={"spieler": k}).json["ergebnis"]
    assert (r["transfers"], r["punkteabzug"]) == (1, 0)
    db.als_postgres()
    assert db.zeilen("select spieler_raus_id, spieler_rein_id from transfer where spielrunde_id = %s",
                     [welt["runden"][3]]) == [(a, y)]


def test_vorschau_meldet_regelverstoss(app, lokal, standard_kader):
    c, _ = team_mit_kader(app, lokal, standard_kader)
    r = c.post("/transfers/vorschau", json={"spieler": standard_kader[:14]})
    assert r.status_code == 400 and "15 Spieler" in r.json["fehler"]
    assert c.post("/transfers/vorschau", json={"spieler": "abc"}).status_code == 400
    assert c.post("/transfers/vorschau", json=[1, 2]).status_code == 400


# Auswertung von A bis Z (FSL-41 bis FSL-44, FSL-46) -----------------------------------------------

def test_runde_von_der_deadline_bis_final(app, lokal, job_db, db, welt, standard_kader):
    c, uid = team_mit_kader(app, lokal, standard_kader)
    r2, r3 = welt["runden"][2], welt["runden"][3]
    db.als_postgres()
    captain, vize = (db.wert(f"select spieler_id from kader_eintrag where team_id = %s and {s}", [uid])
                     for s in ("ist_captain", "ist_vize"))
    spiele = spiele_der_runde(db, r2)
    db.conn.execute("update spiel set anpfiff = anpfiff - interval '1 day 3 hours' where spielrunde_id = %s", [r2])
    runde_starten(db, r2, "5 hours")
    sm = FakeSportmonks([fixture(db, s, minuten={captain: 0}, tore={vize: 2}) for s in spiele[:5]]
                        + [fixture(db, spiele[5], state=2, minuten={captain: 0}, tore={vize: 2})])

    auswerten.durchlauf(job_db, sm)
    db.als_postgres()
    assert db.wert("select status::text from spielrunde where id = %s", [r2]) == "laufend"
    assert db.wert("select count(*) from kader_eintrag where team_id = %s and spielrunde_id = %s", [uid, r3]) == 15

    # Während der Runde zeigt «Mein Team» die Punkte
    assert c.get("/team/").location == "/punkte/2"
    assert "Runde läuft" in c.get("/punkte/2").text

    # Letztes Spiel fertig: Vize doppelt, Captain ausgewechselt
    sm.fixtures[-1]["state_id"] = 5
    auswerten.durchlauf(job_db, sm)
    db.als_postgres()
    faktoren = dict(db.zeilen("select spieler_id, faktor from kader_eintrag where team_id = %s and spielrunde_id = %s", [uid, r2]))
    assert faktoren[captain] == 0 and faktoren[vize] == 2 and sum(faktoren.values()) == 12
    assert db.conn.execute("select stand::text, minuten from spieler_statistik where spieler_id = %s", [captain]).fetchone() == ("provisorisch", 0)
    pos = db.wert("select position::text from spieler where id = %s", [vize])
    tor = {"TH": 10, "VE": 6, "MF": 5, "ST": 4}[pos]
    # 10 andere mit 90 Minuten und 1 Gegentor je 2 Punkte, der Vize mit zwei Toren doppelt
    erwartet = 10 * 2 + 2 * (2 + 2 * tor)
    assert db.conn.execute("select punkte_brutto, punkte, provisorisch from team_runde where team_id = %s and spielrunde_id = %s",
                           [uid, r2]).fetchone() == (erwartet, erwartet, True)

    # Zweiter Lauf ändert nichts (DAT-06)
    stand = db.zeilen("select * from team_runde order by 1, 2")
    auswerten.durchlauf(job_db, sm)
    db.als_postgres()
    assert db.zeilen("select * from team_runde order by 1, 2") == stand

    # Korrektur von Sportmonks vor dem Festschreiben zählt (PKT-06), danach ist die Runde final
    sm.fixtures = [fixture(db, s, minuten={captain: 0}, tore={vize: 1}) for s in spiele]
    auswerten.durchlauf(job_db, sm, jetzt=datetime.now(timezone.utc) + timedelta(days=2))
    db.als_postgres()
    assert db.conn.execute("select punkte, provisorisch from team_runde where team_id = %s and spielrunde_id = %s",
                           [uid, r2]).fetchone() == (erwartet - 2 * tor, False)
    assert db.conn.execute("select status::text, final_am is not null from spielrunde where id = %s", [r2]).fetchone() == ("final", True)

    # Punkteseite, Rangliste und Einsicht für andere
    assert "final" in c.get("/punkte/2").text
    assert str(erwartet - 2 * tor) in c.get("/ranglisten/").text
    beat, _ = anmelden(app, lokal, "beat@test.ch")
    assert beat.get(f"/manager/{uid}/2").status_code == 200
    assert beat.get(f"/manager/{uid}/3").status_code == 404          # vor der Deadline nicht sichtbar
    assert c.get("/team/").status_code == 200                       # Runde fertig: wieder die Aufstellung


def test_nachholspiel_zaehlt_mit_dem_alten_kader(app, lokal, job_db, db, welt, standard_kader):
    c, uid = team_mit_kader(app, lokal, standard_kader)
    r2, r3, r4 = (welt["runden"][n] for n in (2, 3, 4))
    spiele = spiele_der_runde(db, r2)
    st = standard_kader[-3]                                          # ST aus Verein 0, spielt im ersten Spiel
    db.conn.execute("update spiel set anpfiff = now() - interval '4 days' where spielrunde_id = %s", [r2])
    runde_starten(db, r2, "4 days 2 hours")
    db.conn.execute("update spiel set status = 'verschoben' where id = %s", [spiele[0]])
    sm = FakeSportmonks([fixture(db, s) for s in spiele[1:]])
    auswerten.durchlauf(job_db, sm)
    db.als_postgres()
    vorher = db.wert("select punkte from team_runde where team_id = %s and spielrunde_id = %s", [uid, r2])
    assert db.wert("select status::text from spielrunde where id = %s", [r2]) == "provisorisch"

    # Der Stürmer wird verkauft, zwei Runden vergehen, dann wird nachgeholt und er trifft dreimal
    neu = [welt["spieler"][(5, "ST")][0] if i == st else i for i in standard_kader]
    assert c.post("/transfers/bestaetigen", json={"spieler": neu}).json["ok"]
    for r in (r3, r4):
        runde_starten(db, r)
    db.conn.execute("update spiel set status = 'geplant', anpfiff = now() - interval '3 hours' where id = %s", [spiele[0]])
    sm.fixtures = [fixture(db, spiele[0], tore={st: 3})]
    auswerten.durchlauf(job_db, sm)
    db.als_postgres()
    nachher = db.wert("select punkte from team_runde where team_id = %s and spielrunde_id = %s", [uid, r2])
    assert nachher >= vorher + 10
    assert db.wert("select punkte from kader_eintrag where team_id = %s and spielrunde_id = %s and spieler_id = %s", [uid, r2, st]) == 14
    assert db.wert("select count(*) from kader_eintrag where team_id = %s and spielrunde_id = %s and spieler_id = %s", [uid, r3, st]) == 0


def test_unbekannter_spieler_wird_ohne_preis_angelegt(lokal, job_db, db, welt):
    r1 = welt["runden"][1]
    s = spiele_der_runde(db, r1)[0]
    f = fixture(db, s)
    f["lineups"].append({"player_id": 99999, "team_id": f["participants"][0]["id"], "type_id": 12, "position_id": 27,
                         "player_name": "Neuer Junior", "details": []})
    auswerten.durchlauf(job_db, FakeSportmonks([f]))
    db.als_postgres()
    assert db.conn.execute("select anzeigename, position::text, preis from spieler where sportmonks_id = 99999").fetchone() \
        == ("Neuer Junior", "ST", None)
    assert "Neuer Junior" in db.wert("select meldung from import_lauf order by id desc limit 1")


def test_abgebrochenes_spiel_wird_nachgespielt(app, lokal, job_db, db, welt, standard_kader):
    """Wie Basel - Zürich: abgebrochen, alle anderen Spiele fertig, Wochen später nachgespielt."""
    c, uid = team_mit_kader(app, lokal, standard_kader)
    r2 = welt["runden"][2]
    spiele = spiele_der_runde(db, r2)
    st = standard_kader[-3]
    db.conn.execute("update spiel set anpfiff = now() - interval '4 days' where spielrunde_id = %s", [r2])
    runde_starten(db, r2, "4 days 2 hours")

    def stand():
        db.als_postgres()
        return (db.wert("select status::text from spielrunde where id = %s", [r2]),
                db.wert("select punkte from team_runde where team_id = %s and spielrunde_id = %s", [uid, r2]))
    abbruch = fixture(db, spiele[0], state=15, tore={st: 1})
    rest = [fixture(db, s) for s in spiele[1:]]
    auswerten.durchlauf(job_db, FakeSportmonks([abbruch] + rest))
    status, vorher = stand()
    assert status == "provisorisch"
    auswerten.durchlauf(job_db, FakeSportmonks([abbruch] + rest), jetzt=datetime.now(timezone.utc) + timedelta(days=30))
    assert stand() == ("provisorisch", vorher)                       # auch nach Wochen nicht final

    db.conn.execute("update spiel set anpfiff = now() - interval '3 hours', status = 'geplant' where id = %s", [spiele[0]])
    auswerten.durchlauf(job_db, FakeSportmonks([fixture(db, spiele[0], tore={st: 2})]))
    status, nachher = stand()
    assert status == "provisorisch" and nachher > vorher
    auswerten.durchlauf(job_db, FakeSportmonks([fixture(db, spiele[0], tore={st: 2})]),
                        jetzt=datetime.now(timezone.utc) + timedelta(days=2))
    assert stand() == ("final", nachher)


def test_preisliste_herunterladen_ausfuellen_hochladen(app, lokal, db, welt):
    import io
    a, _ = anmelden(app, lokal, "admin@test.ch", admin=True)
    zeilen = a.get("/admin/preise/vorlage.csv").data.decode("utf-8-sig").splitlines()
    db.als_postgres()
    assert zeilen[0] == "sportmonks_id;Spieler;Verein;Position;Preis"
    assert len(zeilen) == 1 + db.wert("select count(*) from spieler where aktiv and sportmonks_id is not null")
    voll = "\n".join([zeilen[0]] + [z + "7.5" for z in zeilen[1:4]] + zeilen[4:] + ["999999;Neu;X;TH;4"])
    r = a.post("/admin/preise", data={"datei": (io.BytesIO(voll.encode("cp1252")), "p.csv"), "aktion": "vorschau"})
    assert "3 Preise übernehmen" in r.text and "999999" in r.text and "ohne Preis" in r.text
    db.als_postgres()
    assert db.wert("select count(*) from spieler where preis = 7.5") == 0
    a.post("/admin/preise", data={"text": voll, "aktion": "uebernehmen"})
    db.als_postgres()
    assert db.wert("select count(*) from spieler where preis = 7.5") == 3
    # Mit Haken: leere Felder nehmen Spieler aus dem Verkauf
    leer = "\n".join([zeilen[0], zeilen[1]])
    r = a.post("/admin/preise", data={"datei": (io.BytesIO(leer.encode()), "p.csv"), "aktion": "vorschau", "leere": "entfernen"})
    assert "nicht kaufbar" in r.text and 'name="leere" value="entfernen"' in r.text
    a.post("/admin/preise", data={"text": leer, "aktion": "uebernehmen", "leere": "entfernen"})
    db.als_postgres()
    assert db.wert("select count(*) from spieler where preis = 7.5") == 2
    assert db.wert("select preis from spieler where sportmonks_id = %s", [int(zeilen[1].split(";")[0])]) is None
    m, _ = anmelden(app, lokal, "anna@test.ch")
    assert m.get("/admin/preise/vorlage.csv").status_code == 403


def test_abgebrochenes_spiel_verliert_live_werte(lokal, job_db, db, welt):
    r1 = welt["runden"][1]
    s = spiele_der_runde(db, r1)[0]
    auswerten.durchlauf(job_db, FakeSportmonks([fixture(db, s, state=2)]))
    db.als_postgres()
    assert db.wert("select count(*) from spieler_statistik where spiel_id = %s", [s]) > 0
    auswerten.durchlauf(job_db, FakeSportmonks([fixture(db, s, state=15)]))
    db.als_postgres()
    assert db.wert("select count(*) from spieler_statistik where spiel_id = %s", [s]) == 0


def test_fehler_im_job_wird_protokolliert(lokal, job_db, db):
    class Kaputt:
        calls = 0

        def spiele_mit_statistik(self, *_):
            raise SportmonksFehler("Sportmonks nicht erreichbar")
    with pytest.raises(SportmonksFehler):
        auswerten.durchlauf(job_db, Kaputt())
    db.als_postgres()
    assert db.conn.execute("select status, meldung from import_lauf").fetchone() == ("fehler", "SportmonksFehler: Sportmonks nicht erreichbar")


# Stammdaten-Import (FSL-16 bis FSL-20) -----------------------------------------------------------------

def _stammdaten(welt, db):
    db.als_postgres()
    vereine = [{"sportmonks_id": i, "name": n, "kuerzel": k} for i, n, k in db.zeilen("select sportmonks_id, name, kuerzel from verein")]
    spieler = [{"sportmonks_id": i, "verein_sm": v + 1000, "anzeigename": n, "position": p, "aktiv": True} for i, v, n, p in
               db.zeilen("select sportmonks_id, verein_id, anzeigename, position::text from spieler")]
    s, heim, gast, r = db.conn.execute("select sportmonks_id, heim_verein_id, gast_verein_id, spielrunde_id from spiel order by id limit 1").fetchone()
    return importieren.Stammdaten(
        saison={"sportmonks_id": 28121, "name": "2027/28", "aktiv": True}, vereine=vereine, spieler=spieler,
        runden=[{"nummer": n, "sportmonks_id": 5000 + n} for n in (1, 2)],
        spiele=[{"sportmonks_id": s, "runde_nummer": 2, "heim_sm": heim + 1000, "gast_sm": gast + 1000,
                 "anpfiff": "2027-02-01T17:00:00+00:00", "status": "geplant", "tore_heim": None, "tore_gast": None}]), s, r


def test_import_idempotent_mit_vereinswechsel_abgang_und_ausfall(lokal, job_db, db, welt):
    d, spiel_sm, runde_vorher = _stammdaten(welt, db)
    abgang = d.spieler.pop()
    d.spieler[0]["verein_sm"] = d.vereine[5]["sportmonks_id"]
    d.ausfaelle = [{"sportmonks_id": 1, "spieler_sm": d.spieler[0]["sportmonks_id"], "typ": "verletzung", "grund": None,
                    "von": "2026-12-01", "bis": None}]
    importieren.schreiben(job_db, d)
    db.als_postgres()
    stand = [db.zeilen(f"select * from {t} order by id") for t in ("verein", "spieler", "spiel", "spieler_ausfall")]
    importieren.schreiben(job_db, d)
    db.als_postgres()
    assert [db.zeilen(f"select * from {t} order by id") for t in ("verein", "spieler", "spiel", "spieler_ausfall")] == stand
    assert db.wert("select aktiv from spieler where sportmonks_id = %s", [abgang["sportmonks_id"]]) is False
    assert db.wert("select verein_id + 1000 from spieler where sportmonks_id = %s", [d.spieler[0]["sportmonks_id"]]) == d.vereine[5]["sportmonks_id"]
    assert db.wert("select spielrunde_id from spiel where sportmonks_id = %s", [spiel_sm]) == runde_vorher     # PKT-07
    assert db.zeilen("select name from saison where aktiv") == [("2027/28",)]
    d.ausfaelle = []
    importieren.schreiben(job_db, d)
    db.als_postgres()
    assert db.wert("select bis is not null from spieler_ausfall")


def test_import_nimmt_verein_des_letzten_aufgebots(lokal, job_db, db, welt):
    d, *_ = _stammdaten(welt, db)
    s = d.spieler[0]
    alt = s["verein_sm"]
    neu = next(v["sportmonks_id"] for v in d.vereine if v["sportmonks_id"] != alt)
    spiele = [z[0] for z in db.zeilen("select id from spiel order by anpfiff limit 2")]
    for spiel_id, verein in zip(spiele, (neu, alt)):                 # zuerst neu, zuletzt wieder alt
        db.conn.execute("insert into spieler_statistik (spiel_id, spieler_id, verein_id, minuten, stand) values (%s, %s, %s, 90, 'final')",
                        [spiel_id, s["sportmonks_id"] - 1000, verein - 1000])
    d.mehrfach = {s["sportmonks_id"]: {alt, neu}}
    s["verein_sm"] = neu
    importieren.schreiben(job_db, d)
    db.als_postgres()
    assert db.wert("select verein_id + 1000 from spieler where sportmonks_id = %s", [s["sportmonks_id"]]) == alt


def test_leeres_kader_bricht_den_import_ab():
    class Leer:
        def aktuelle_saison(self): return {"id": 1, "name": "2026/2027"}
        def vereine(self, _): return [{"id": 1, "name": "Thun"}]
        def kader(self, *_): return []
    with pytest.raises(SportmonksFehler, match="kein Kader für Thun"):
        importieren.holen(Leer())


# Konto löschen (FSL-27) -----------------------------------------------------------------------------------

def test_konto_loeschen(app, lokal, db, welt, standard_kader):
    c, uid = team_mit_kader(app, lokal, standard_kader)
    beat, _ = team_mit_kader(app, lokal, standard_kader, "beat@test.ch", "Beats Elf")
    runde_starten(db, welt["runden"][2])
    assert "Annas Elf" in beat.get("/ranglisten/").text
    c.post("/konto/loeschen", data={"bestaetigung": "nein"})
    db.als_postgres()
    assert db.wert("select count(*) from auth.users where id = %s", [uid]) == 1
    c.post("/konto/loeschen", data={"bestaetigung": "löschen"})
    db.als_postgres()
    for tabelle, spalte in (("auth.users", "id"), ("team", "id"), ("team_runde", "team_id"), ("kader_eintrag", "team_id")):
        assert db.wert(f"select count(*) from {tabelle} where {spalte} = %s", [uid]) == 0
    assert db.wert("select count(*) from team") == 1
    assert c.get("/konto/").status_code == 302                       # abgemeldet
    seite = beat.get("/ranglisten/").text
    assert "Annas Elf" not in seite and "Beats Elf" in seite


def test_konto_loeschen_nur_mit_login(db, welt):
    db.als_anon()
    with pytest.raises(psycopg.Error):
        db.conn.execute("select konto_loeschen()")


# Free Hit (FSL-39) -------------------------------------------------------------------------------------------

def test_aufstellung_vor_dem_job_zeigt_nach_free_hit_das_alte_kader(app, lokal, db, welt, standard_kader):
    from app import daten
    c, uid = team_mit_kader(app, lokal, standard_kader)
    runde_starten(db, welt["runden"][2])
    db.als(uid)
    db.wert("select chip_setzen(%s, 'free_hit')", [welt["runden"][3]])
    neu = [welt["spieler"][(8, "VE")][0] if i == standard_kader[2] else i for i in standard_kader]
    kader_speichern(db, welt["runden"][3], neu)
    runde_starten(db, welt["runden"][3])
    with app.test_request_context():
        from app.supabase_client import get_supabase
        get_supabase().auth.sign_in_with_password({"email": "anna@test.ch", "password": "Passwort1"})
        eintraege, _ = daten.kader(uid, welt["runden"][4])
    assert {e["spieler_id"] for e in eintraege} == set(standard_kader)
