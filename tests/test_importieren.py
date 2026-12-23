"""Umwandlung der Sportmonks-Antworten in Tabellenzeilen (ohne API, ohne Datenbank)."""

from jobs import importieren as imp


def test_saison_name():
    assert imp.saison_name("2026/2027") == "2026/27"


def test_verein_kuerzel_hoechstens_drei_zeichen():
    assert imp.verein_zeile({"id": 1, "name": "Lugano", "short_code": "LUGA"})["kuerzel"] == "LUG"
    assert imp.verein_zeile({"id": 2, "name": "St. Gallen", "short_code": "SG"})["kuerzel"] == "SG"
    assert imp.verein_zeile({"id": 3, "name": "Thun", "short_code": None})["kuerzel"] == "THU"


def test_spieler_position_aus_spielerdaten():
    eintrag = {"position_id": None, "player": {"id": 7, "position_id": 24, "display_name": "Max Muster",
                                               "firstname": "Max", "lastname": "Muster", "date_of_birth": "2000-01-02"}}
    z = imp.spieler_zeile(eintrag, 99)
    assert z["position"] == "TH" and z["verein_sm"] == 99 and z["geburtsdatum"] == "2000-01-02"


def test_spieler_ohne_position_wird_uebersprungen():
    assert imp.spieler_zeile({"player": {"id": 7, "position_id": None, "display_name": "X"}}, 1) is None


def _fixture(state_id, scores=()):
    return {
        "id": 5, "state_id": state_id, "starting_at": "2026-12-12 17:00:00",
        "participants": [{"id": 10, "meta": {"location": "home"}}, {"id": 11, "meta": {"location": "away"}}],
        "scores": [{"description": d, "score": {"goals": g, "participant": p}} for d, p, g in scores],
    }


def test_beendetes_spiel_mit_resultat_in_utc():
    z = imp.spiel_zeile(_fixture(5, [("1ST_HALF", "home", 0), ("CURRENT", "home", 2), ("CURRENT", "away", 1)]), 17)
    assert z == {"sportmonks_id": 5, "runde_nummer": 17, "heim_sm": 10, "gast_sm": 11,
                 "anpfiff": "2026-12-12T17:00:00+00:00", "status": "beendet", "tore_heim": 2, "tore_gast": 1}


def test_geplantes_und_verschobenes_spiel_ohne_tore():
    assert imp.spiel_zeile(_fixture(1), 1)["status"] == "geplant"
    z = imp.spiel_zeile(_fixture(10, [("CURRENT", "home", 0)]), 1)
    assert z["status"] == "verschoben" and z["tore_heim"] is None


def test_ausfall_nur_aktuelle_saison():
    alt = {"id": 1, "player_id": 2, "category": "injury", "start_date": "2025-01-01", "end_date": "2025-03-01", "completed": True}
    neu = {"id": 3, "player_id": 2, "category": "suspended", "start_date": "2026-12-14", "end_date": "2026-12-21",
           "completed": False, "type": {"name": "Yellow Card Suspension"}}
    assert imp.ausfall_zeile(alt, "2026-07-25") is None
    assert imp.ausfall_zeile(neu, "2026-07-25") == {"sportmonks_id": 3, "spieler_sm": 2, "typ": "sperre",
                                                    "grund": "Yellow Card Suspension", "von": "2026-12-14", "bis": "2026-12-21"}


def test_platzhalterpreis_stabil_und_im_rahmen():
    for sm_id in range(1000):
        for pos in ("TH", "VE", "MF", "ST"):
            p = imp.platzhalterpreis(sm_id, pos)
            assert 4.0 <= p <= 10.0 and (p * 2).is_integer()
    assert imp.platzhalterpreis(42, "MF") == imp.platzhalterpreis(42, "MF")
