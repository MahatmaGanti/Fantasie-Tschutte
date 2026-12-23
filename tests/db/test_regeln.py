"""Spielregeln in den Datenbankfunktionen und RLS (docs/datenmodell.md)."""

import psycopg
import pytest

from .conftest import STANDARD, kader_von_vereinen


def team_anlegen(db, uid, name):
    db.als(uid)
    db.conn.execute("insert into team (id, name) values (%s, %s)", [uid, name])


def kader_speichern(db, runde, ids):
    return db.wert("select kader_speichern(%s, %s)", [runde, ids])


def deadline_ablaufen(db, runde_id):
    """Simuliert: Deadline vorbei, Job friert ein und legt die nächste Runde an."""
    db.als_postgres()
    db.conn.execute("update spielrunde set deadline = now() - interval '1 minute' where id = %s", [runde_id])
    db.als_service()
    db.wert("select runde_vorbereiten_alle(%s)", [runde_id])


def kader(db, uid, runde):
    db.als_postgres()
    return db.zeilen(
        "select spieler_id, platz, kaufpreis, ist_captain, ist_vize from kader_eintrag "
        "where team_id = %s and spielrunde_id = %s order by platz",
        [uid, runde],
    )


def team_runde(db, uid, runde):
    db.als_postgres()
    return db.conn.execute(
        "select gratis_transfers, transfers_total, transfers_bezahlt, transfer_abzug "
        "from team_runde where team_id = %s and spielrunde_id = %s",
        [uid, runde],
    ).fetchone()


# Deadline und Spielplan ------------------------------------------------------

def test_deadline_ist_erster_anpfiff_minus_90_minuten(db, welt):
    r2 = welt["runden"][2]
    diff = db.wert(
        "select extract(epoch from (select min(anpfiff) from spiel where spielrunde_id = %s) - deadline) "
        "from spielrunde where id = %s",
        [r2, r2],
    )
    assert diff == 90 * 60


def test_verschobenes_erstes_spiel_verschiebt_deadline(db, welt):
    r2 = welt["runden"][2]
    vorher = db.wert("select deadline from spielrunde where id = %s", [r2])
    db.conn.execute(
        "update spiel set status = 'verschoben' where id = "
        "(select id from spiel where spielrunde_id = %s order by anpfiff limit 1)",
        [r2],
    )
    nachher = db.wert("select deadline from spielrunde where id = %s", [r2])
    assert abs((nachher - vorher).total_seconds() - 3600) < 1


def test_abgelaufene_deadline_bleibt(db, welt):
    r1 = welt["runden"][1]
    vorher = db.wert("select deadline from spielrunde where id = %s", [r1])
    db.conn.execute("update spiel set anpfiff = anpfiff + interval '1 day' where spielrunde_id = %s", [r1])
    assert db.wert("select deadline from spielrunde where id = %s", [r1]) == vorher


# Kader zusammenstellen -------------------------------------------------------

def test_erstes_kader(db, welt, standard_kader):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    res = kader_speichern(db, welt["runden"][2], standard_kader)
    assert res["restbudget"] == 25
    assert res["punkteabzug"] == 0
    zeilen = kader(db, anna, welt["runden"][2])
    assert [z[1] for z in zeilen] == list(range(1, 16))
    assert sum(z[3] for z in zeilen) == 1 and sum(z[4] for z in zeilen) == 1
    db.als_postgres()
    assert db.wert("select erste_runde_id from team where id = %s", [anna]) == welt["runden"][2]


@pytest.mark.parametrize(
    "aendern, meldung",
    [
        (lambda ids: ids[:14], "genau 15"),
        (lambda ids: ids[:14] + ids[:1], "nur einmal"),
    ],
)
def test_kader_grundregeln(db, welt, standard_kader, aendern, meldung):
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    with pytest.raises(psycopg.Error, match=meldung):
        kader_speichern(db, welt["runden"][2], aendern(standard_kader))


def test_kader_positionen(db, welt):
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    ids = kader_von_vereinen(welt, [(0, "TH", 1)] + STANDARD[2:] + [(3, "ST", 1)])
    with pytest.raises(psycopg.Error, match="2 TH, 5 VE, 5 MF und 3 ST"):
        kader_speichern(db, welt["runden"][2], ids)


def test_max_3_pro_verein(db, welt):
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    plan = [(0, "TH", 1), (1, "TH", 1), (0, "VE", 2)] + STANDARD[4:]  # Verein 0: TH, 2 VE, ST
    with pytest.raises(psycopg.Error, match="Maximal 3 Spieler pro Verein"):
        kader_speichern(db, welt["runden"][2], kader_von_vereinen(welt, plan))


def test_budget(db, welt, standard_kader):
    db.als_postgres()
    db.conn.execute("update spieler set preis = 12.0 where id = any(%s)", [standard_kader[:5]])
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    with pytest.raises(psycopg.Error, match="Budget ist 100 Mio"):
        kader_speichern(db, welt["runden"][2], standard_kader)


def test_spieler_ohne_preis_nicht_kaufbar(db, welt, standard_kader):
    db.als_postgres()
    db.conn.execute("update spieler set preis = null where id = %s", [standard_kader[0]])
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    with pytest.raises(psycopg.Error, match="Nicht kaufbar"):
        kader_speichern(db, welt["runden"][2], standard_kader)


def test_nach_deadline_gesperrt(db, welt, standard_kader):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    db.als_postgres()
    db.conn.execute("update spielrunde set deadline = now() - interval '1 second' where id = %s",
                    [welt["runden"][2]])
    db.als(anna)
    with pytest.raises(psycopg.Error, match="Deadline von Runde 2 ist vorbei"):
        kader_speichern(db, welt["runden"][2], standard_kader)


def test_nur_naechste_runde_aenderbar(db, welt, standard_kader):
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    with pytest.raises(psycopg.Error, match="nur für die nächste Spielrunde"):
        kader_speichern(db, welt["runden"][3], standard_kader)


def test_ohne_team_kein_kader(db, welt, standard_kader):
    db.als(welt["users"]["anna"])
    with pytest.raises(psycopg.Error, match="zuerst ein Team"):
        kader_speichern(db, welt["runden"][2], standard_kader)


# Transfers -------------------------------------------------------------------

@pytest.fixture
def anna_in_runde_3(db, welt, standard_kader):
    """Anna hat ihr erstes Kader in Runde 2, die Deadline ist vorbei, Runde 3 ist offen."""
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    deadline_ablaufen(db, welt["runden"][2])
    db.als(anna)
    return anna


def test_vorrunde_wird_uebernommen(db, welt, standard_kader, anna_in_runde_3):
    assert kader(db, anna_in_runde_3, welt["runden"][3]) == kader(db, anna_in_runde_3, welt["runden"][2])
    assert team_runde(db, anna_in_runde_3, welt["runden"][3])[0] == 1


def test_erste_runde_transfers_gratis(db, welt, standard_kader):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    neu = standard_kader.copy()
    neu[2] = welt["spieler"][(11, "VE")][0]
    neu[3] = welt["spieler"][(10, "VE")][0]
    db.als(anna)
    res = kader_speichern(db, welt["runden"][2], neu)
    assert res["transfers"] == 2 and res["punkteabzug"] == 0


def test_transfer_kostet_4_punkte_ueber_gratis(db, welt, standard_kader, anna_in_runde_3):
    neu = standard_kader.copy()
    neu[2] = welt["spieler"][(11, "VE")][0]
    neu[3] = welt["spieler"][(10, "VE")][0]
    res = kader_speichern(db, welt["runden"][3], neu)
    assert res["transfers"] == 2 and res["gratis_transfers"] == 1 and res["punkteabzug"] == 4
    # Der Zugang übernimmt den Platz des Abgangs
    plaetze = {z[0]: z[1] for z in kader(db, anna_in_runde_3, welt["runden"][3])}
    alt = {z[0]: z[1] for z in kader(db, anna_in_runde_3, welt["runden"][2])}
    assert plaetze[neu[2]] == alt[standard_kader[2]]


def test_rueckkauf_hebt_transfer_auf(db, welt, standard_kader, anna_in_runde_3):
    neu = standard_kader.copy()
    neu[2] = welt["spieler"][(11, "VE")][0]
    kader_speichern(db, welt["runden"][3], neu)
    db.als(anna_in_runde_3)
    res = kader_speichern(db, welt["runden"][3], standard_kader)
    assert res["transfers"] == 0 and res["punkteabzug"] == 0


def test_kette_zaehlt_als_ein_transfer(db, welt, standard_kader, anna_in_runde_3):
    a = standard_kader.copy()
    a[2] = welt["spieler"][(11, "VE")][0]
    kader_speichern(db, welt["runden"][3], a)
    b = standard_kader.copy()
    b[2] = welt["spieler"][(10, "VE")][0]
    db.als(anna_in_runde_3)
    res = kader_speichern(db, welt["runden"][3], b)
    assert res["transfers"] == 1
    db.als_postgres()
    assert db.zeilen("select spieler_raus_id, spieler_rein_id from transfer") == [(standard_kader[2], b[2])]


def test_gratis_transfers_max_5(db, welt, standard_kader, anna_in_runde_3):
    db.als_postgres()
    db.conn.execute("update team_runde set gratis_transfers = 5 where spielrunde_id = %s",
                    [welt["runden"][3]])
    deadline_ablaufen(db, welt["runden"][3])
    assert team_runde(db, anna_in_runde_3, welt["runden"][4])[0] == 5


def test_vereinswechsel_erlaubt_4_aber_keinen_kauf(db, welt, standard_kader, anna_in_runde_3):
    # Anna hat TH, ST von Verein 0. Wir geben ihr einen dritten von Verein 0
    # und lassen danach einen Spieler aus Verein 5 zu Verein 0 wechseln.
    neu = standard_kader.copy()
    neu[2] = welt["spieler"][(0, "VE")][0]
    kader_speichern(db, welt["runden"][3], neu)
    db.als_postgres()
    db.conn.execute("update spieler set verein_id = %s where id = %s", [welt["vereine"][0], standard_kader[5]])
    # Ein Transfer ohne Verein 0 geht trotz 4 Spielern von Verein 0
    ok = neu.copy()
    ok[7] = welt["spieler"][(6, "MF")][0]
    db.als(anna_in_runde_3)
    kader_speichern(db, welt["runden"][3], ok)
    # Ein weiterer Kauf von Verein 0 geht nicht
    nein = ok.copy()
    nein[8] = welt["spieler"][(0, "MF")][0]
    with pytest.raises(psycopg.Error, match="Maximal 3 Spieler pro Verein"):
        kader_speichern(db, welt["runden"][3], nein)


# Aufstellung -----------------------------------------------------------------

def test_aufstellung(db, welt, standard_kader):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    r2 = welt["runden"][2]
    kader_speichern(db, r2, standard_kader)
    reihe = [z[0] for z in kader(db, anna, r2)]
    # 3-5-2: Verteidiger auf Platz 5 mit Mittelfeldspieler auf der Bank (14) tauschen
    reihe[4], reihe[13] = reihe[13], reihe[4]
    db.als(anna)
    db.conn.execute("select aufstellung_speichern(%s, %s, %s, %s)", [r2, reihe, reihe[9], reihe[10]])
    zeilen = kader(db, anna, r2)
    assert [z[0] for z in zeilen] == reihe
    assert [z[0] for z in zeilen if z[3]] == [reihe[9]]


@pytest.mark.parametrize(
    "tausche, captain_platz, meldung",
    [
        ([(1, 11)], 9, "genau 1 Torhüter"),               # zweiter TH in die Startelf
        ([(1, 13), (2, 14)], 9, "mindestens 3 Verteidiger"),
        ([(9, 12), (10, 13)], 1, "mindestens 1 Stürmer"),
        ([], 12, "in der Startelf"),                      # Captain auf der Bank
    ],
)
def test_aufstellung_regeln(db, welt, standard_kader, tausche, captain_platz, meldung):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    r2 = welt["runden"][2]
    kader_speichern(db, r2, standard_kader)
    reihe = [z[0] for z in kader(db, anna, r2)]
    for a, b in tausche:
        reihe[a], reihe[b] = reihe[b], reihe[a]
    db.als(anna)
    with pytest.raises(psycopg.Error, match=meldung):
        db.conn.execute("select aufstellung_speichern(%s, %s, %s, %s)",
                        [r2, reihe, reihe[captain_platz], reihe[5]])


# Chips -----------------------------------------------------------------------

def test_wildcard_macht_transfers_gratis_und_bleibt(db, welt, standard_kader, anna_in_runde_3):
    r3 = welt["runden"][3]
    neu = standard_kader.copy()
    neu[2] = welt["spieler"][(11, "VE")][0]
    neu[3] = welt["spieler"][(10, "VE")][0]
    kader_speichern(db, r3, neu)
    db.conn.execute("select chip_setzen(%s, 'wildcard')", [r3])
    assert team_runde(db, anna_in_runde_3, r3)[3] == 0
    db.als(anna_in_runde_3)
    with pytest.raises(psycopg.Error, match="nicht mehr zurückgenommen"):
        db.conn.execute("select chip_entfernen(%s)", [r3])


def test_ein_chip_pro_runde_und_halbsaison(db, welt, standard_kader, anna_in_runde_3):
    r3, r4 = welt["runden"][3], welt["runden"][4]
    db.conn.execute("select chip_setzen(%s, 'bench_boost')", [r3])
    with pytest.raises(psycopg.Error, match="nur ein Chip"):
        db.conn.execute("select chip_setzen(%s, 'triple_captain')", [r3])
    deadline_ablaufen(db, r3)
    db.als(anna_in_runde_3)
    with pytest.raises(psycopg.Error, match="schon eingesetzt"):
        db.conn.execute("select chip_setzen(%s, 'bench_boost')", [r4])
    db.conn.execute("select chip_setzen(%s, 'triple_captain')", [r4])


def test_chip_zuruecknehmen(db, welt, standard_kader, anna_in_runde_3):
    r3 = welt["runden"][3]
    db.conn.execute("select chip_setzen(%s, 'triple_captain')", [r3])
    db.conn.execute("select chip_entfernen(%s)", [r3])
    db.conn.execute("select chip_setzen(%s, 'triple_captain')", [r3])


def test_wildcard_nicht_in_erster_runde(db, welt, standard_kader):
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    db.als(welt["users"]["anna"])
    with pytest.raises(psycopg.Error, match="ohnehin gratis"):
        db.conn.execute("select chip_setzen(%s, 'wildcard')", [welt["runden"][2]])


def test_free_hit_stellt_altes_kader_wieder_her(db, welt, standard_kader, anna_in_runde_3):
    r3, r4 = welt["runden"][3], welt["runden"][4]
    db.conn.execute("select chip_setzen(%s, 'free_hit')", [r3])
    neu = standard_kader.copy()
    neu[2] = welt["spieler"][(11, "VE")][0]
    neu[3] = welt["spieler"][(10, "VE")][0]
    db.als(anna_in_runde_3)
    res = kader_speichern(db, r3, neu)
    assert res["punkteabzug"] == 0
    deadline_ablaufen(db, r3)
    assert kader(db, anna_in_runde_3, r4) == kader(db, anna_in_runde_3, welt["runden"][2])
    # Der gesparte Gratis-Transfer bleibt erhalten: 1 + 1
    assert team_runde(db, anna_in_runde_3, r4)[0] == 2


# Row Level Security ------------------------------------------------------------

def test_anon_liest_stammdaten_aber_keine_teams(db, welt):
    db.als_anon()
    assert db.wert("select count(*) from spieler") == 180
    assert db.wert("select count(*) from v_spieler_liste") == 180
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.wert("select count(*) from team")
    db.als_anon()
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.wert("select count(*) from v_rangliste_gesamt")


def test_kein_fremdes_team_anlegen(db, welt):
    db.als(welt["users"]["anna"])
    with pytest.raises(psycopg.Error, match="row-level security"):
        db.conn.execute("insert into team (id, name) values (%s, 'Fremd')", [welt["users"]["beat"]])


def test_teamname_eindeutig(db, welt):
    team_anlegen(db, welt["users"]["anna"], "Annas Elf")
    with pytest.raises(psycopg.errors.UniqueViolation):
        team_anlegen(db, welt["users"]["beat"], "annas elf")


def test_kader_nicht_direkt_schreibbar(db, welt, standard_kader):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    db.als(anna)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.conn.execute("update kader_eintrag set kaufpreis = 0.1")
    db.als(anna)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.conn.execute("update team set erste_runde_id = null")


def test_interne_funktionen_gesperrt(db, welt):
    db.als(welt["users"]["anna"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.conn.execute("select runde_vorbereiten_alle(1)")


def test_fremdes_kader_erst_nach_deadline(db, welt, standard_kader):
    anna, beat = welt["users"]["anna"], welt["users"]["beat"]
    team_anlegen(db, anna, "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    team_anlegen(db, beat, "Beats Boys")
    assert db.wert("select count(*) from kader_eintrag where team_id = %s", [anna]) == 0
    deadline_ablaufen(db, welt["runden"][2])
    db.als(beat)
    assert db.wert("select count(*) from kader_eintrag where team_id = %s and spielrunde_id = %s",
                   [anna, welt["runden"][2]]) == 15
    # Die neue offene Runde bleibt verborgen
    assert db.wert("select count(*) from kader_eintrag where team_id = %s and spielrunde_id = %s",
                   [anna, welt["runden"][3]]) == 0


def test_rangliste_mit_gleichstand(db, welt, standard_kader):
    anna, beat = welt["users"]["anna"], welt["users"]["beat"]
    team_anlegen(db, anna, "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    team_anlegen(db, beat, "Beats Boys")
    billig = standard_kader.copy()
    billig[14] = welt["spieler"][(3, "ST")][0]
    db.als_postgres()
    db.conn.execute("update spieler set preis = 4.0 where id = %s", [billig[14]])
    db.als(beat)
    kader_speichern(db, welt["runden"][2], billig)
    deadline_ablaufen(db, welt["runden"][2])
    db.als_postgres()
    db.conn.execute("update team_runde set punkte = 50 where spielrunde_id = %s", [welt["runden"][2]])
    db.als(welt["users"]["carla"])
    rangliste = db.zeilen("select teamname, gesamtpunkte, rang from v_rangliste_gesamt order by rang")
    assert rangliste == [("Beats Boys", 50, 1), ("Annas Elf", 50, 2)]


def test_admin_setzt_preis(db, welt):
    sid = welt["spieler"][(0, "TH")][0]
    db.als(welt["users"]["anna"])
    assert db.conn.execute("update spieler set preis = 9.0 where id = %s", [sid]).rowcount == 0
    db.als(welt["users"]["anna"], admin=True)
    assert db.conn.execute("update spieler set preis = 9.0 where id = %s", [sid]).rowcount == 1
    with pytest.raises(psycopg.errors.CheckViolation):
        db.conn.execute("update spieler set preis = 3.0 where id = %s", [sid])


def _preis_setzen(db, welt, sid, preis):
    db.als(welt["users"]["anna"], admin=True)
    db.conn.execute("update spieler set preis = %s where id = %s", [preis, sid])
    db.als_postgres()


def _kaufpreise(db, team, sid):
    return [float(z[0]) for z in db.zeilen(
        "select kaufpreis from kader_eintrag where team_id = %s and spieler_id = %s order by spielrunde_id", [team, sid])]


def test_neuer_preis_gilt_bis_zur_ersten_deadline(db, welt, standard_kader):
    anna = welt["users"]["anna"]
    team_anlegen(db, anna, "Annas Elf")
    kader_speichern(db, welt["runden"][2], standard_kader)
    _preis_setzen(db, welt, standard_kader[0], 12.5)
    assert _kaufpreise(db, anna, standard_kader[0]) == [12.5]
    _preis_setzen(db, welt, standard_kader[0], None)           # nicht mehr kaufbar: Kaufpreis bleibt
    assert _kaufpreise(db, anna, standard_kader[0]) == [12.5]


def test_neuer_preis_aendert_nach_der_ersten_deadline_nichts(db, welt, standard_kader, anna_in_runde_3):
    vorher = _kaufpreise(db, anna_in_runde_3, standard_kader[0])
    _preis_setzen(db, welt, standard_kader[0], 12.5)
    assert len(vorher) == 2 and _kaufpreise(db, anna_in_runde_3, standard_kader[0]) == vorher


def test_private_liga(db, welt):
    anna, beat, carla = (welt["users"][n] for n in ("anna", "beat", "carla"))
    team_anlegen(db, anna, "Annas Elf")
    team_anlegen(db, beat, "Beats Boys")
    team_anlegen(db, carla, "Carlas Club")
    db.als(anna)
    code = db.zeilen("select (liga_erstellen('Büro')).code")[0][0]
    db.als(beat)
    db.wert("select liga_beitreten(%s)", [code.lower()])
    assert db.wert("select count(*) from liga_mitglied") == 2
    db.als(carla)
    assert db.wert("select count(*) from liga") == 0
    with pytest.raises(psycopg.Error, match="keine Liga"):
        db.wert("select liga_beitreten('XXXXXX')")
