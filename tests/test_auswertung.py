"""Punktetabelle, Teampunkte, Statistik-Umwandlung und Rundenablauf (ohne API, ohne Datenbank)."""

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from fantasy import regeln
from fantasy.punkte import STANDARD, auto_wechsel, spielerpunkte, teampunkte
from jobs import auswerten, sportmonks
from jobs.statistik import spieler_statistik

NULL = {"minuten": 90, "tore": 0, "assists": 0, "paraden": 0, "penalty_gehalten": 0, "penalty_verschossen": 0,
        "gelb": 0, "rot": 0, "eigentore": 0, "gegentore": 1}


# Jede Zeile der Punktetabelle in jeder Position (FSL-40) --------------------------

@pytest.mark.parametrize("aenderung, th, ve, mf, st", [
    # Werte aus den Spielregeln, Abschnitt 7. Basis: 90 Minuten, 1 Gegentor = 2 Punkte
    ({"minuten": 1}, 1, 1, 1, 1),
    ({"minuten": 59}, 1, 1, 1, 1),
    ({"minuten": 60}, 2, 2, 2, 2),
    ({"tore": 1}, 12, 8, 7, 6),
    ({"assists": 1}, 5, 5, 5, 5),
    ({"gegentore": 0}, 6, 6, 3, 2),
    ({"gegentore": 0, "minuten": 59}, 1, 1, 1, 1),          # zu null erst ab 60 Minuten
    ({"paraden": 3}, 3, 2, 2, 2),
    ({"paraden": 5}, 3, 2, 2, 2),
    ({"penalty_gehalten": 1}, 7, 2, 2, 2),
    ({"gegentore": 2}, 1, 1, 2, 2),
    ({"gegentore": 5}, 0, 0, 2, 2),
    ({"penalty_verschossen": 1}, 0, 0, 0, 0),
    ({"gelb": 1}, 1, 1, 1, 1),
    ({"rot": 1}, -1, -1, -1, -1),
    ({"eigentore": 1}, 0, 0, 0, 0),
])
def test_punktetabelle(aenderung, th, ve, mf, st):
    erwartet = {"TH": th, "VE": ve, "MF": mf, "ST": st}
    assert {p: spielerpunkte(NULL | aenderung, p)[0] for p in erwartet} == erwartet


def test_punktetabelle_ist_konfiguration():
    assert spielerpunkte(NULL | {"tore": 1}, "ST", STANDARD | {("tor", "ST"): (7, 1)})[0] == 9


# Team: Captain, Vize, Auto-Wechsel, Chips (FSL-38, FSL-41) ---------------------------

def kader(formation="4-4-2", bank=("TH", "VE", "MF", "ST"), fehlt=(), offen=(), punkte=None):
    """Spieler-IDs = Platz 1 bis 15, Captain = 11, Vize = 10, jeder holt 2 Punkte (oder punkte[platz])."""
    ve, mf, st = map(int, formation.split("-"))
    positionen = ["TH"] + ["VE"] * ve + ["MF"] * mf + ["ST"] * st + list(bank)
    return [{"id": i, "platz": i, "position": p, "captain": i == 11, "vize": i == 10,
             "gespielt": i not in fehlt and i not in offen, "offen": i in offen,
             "punkte": 0 if i in fehlt or i in offen else (punkte or {}).get(i, 2)}
            for i, p in enumerate(positionen, start=1)]


def test_summe_der_startelf_mit_captain_doppelt():
    t = teampunkte(kader(punkte={11: 9, 12: 50}))
    assert t.brutto == 10 * 2 + 2 * 9
    assert t.faktoren[11] == 2 and t.faktoren[12] == 0 and t.wechsel == []


def test_vize_uebernimmt_wenn_captain_fehlt():
    t = teampunkte(kader(fehlt=[11], punkte={10: 6}))
    assert t.faktoren[10] == 2
    assert t.wechsel == [(11, 13)]                         # VE kommt für ST, 5-4-1 ist gültig
    assert t.brutto == 9 * 2 + 2 * 6 + 2


def test_captain_und_vize_fehlen():
    t = teampunkte(kader(fehlt=[10, 11], bank=("TH", "MF", "ST", "VE")))
    assert max(t.faktoren.values()) == 1


def test_auto_wechsel_haelt_formation_gueltig():
    # 3-5-2: fehlt ein VE, darf nur ein VE nachrücken, auch wenn er zuletzt auf der Bank sitzt
    k = kader("3-5-2", bank=("TH", "MF", "ST", "VE"), fehlt=[2])
    assert auto_wechsel(k[:11], k[11:]) == [(2, 15)]


def test_auto_wechsel_torhueter_nur_gegen_torhueter():
    k = kader(fehlt=[1])
    assert auto_wechsel(k[:11], k[11:]) == [(1, 12)]
    k = kader(fehlt=[1, 12])
    assert auto_wechsel(k[:11], k[11:]) == []              # kein Feldspieler ins Tor


def test_auto_wechsel_letzter_stuermer():
    k = kader("4-5-1", bank=("TH", "VE", "MF", "ST"), fehlt=[11])
    assert auto_wechsel(k[:11], k[11:]) == [(11, 15)]


def test_auto_wechsel_reihenfolge_und_bank_ohne_einsatz():
    k = kader(fehlt=[6, 7, 13])                            # zwei MF fehlen, der VE auf der Bank auch
    assert auto_wechsel(k[:11], k[11:]) == [(6, 14), (7, 15)]


def test_offenes_spiel_wird_noch_nicht_gewechselt():
    t = teampunkte(kader(offen=[6, 11]))
    assert t.wechsel == [] and t.faktoren[11] == 2 and t.faktoren[10] == 1


def test_triple_captain_auch_fuer_vize():
    assert teampunkte(kader(punkte={11: 5}), "triple_captain").brutto == 20 + 15
    assert teampunkte(kader(fehlt=[11], punkte={10: 5}), "triple_captain").faktoren[10] == 3


def test_bench_boost_zaehlt_alle_15_ohne_wechsel():
    t = teampunkte(kader(fehlt=[2]), "bench_boost")
    assert t.wechsel == [] and t.brutto == 14 * 2 + 2


def test_wildcard_und_free_hit_aendern_die_punkte_nicht():
    assert teampunkte(kader(), "free_hit") == teampunkte(kader(), "wildcard") == teampunkte(kader())


# Transferkosten (FSL-36) -----------------------------------------------------------------

@pytest.mark.parametrize("vorher, gebraucht, danach", [(0, 0, 1), (1, 0, 2), (5, 0, 5), (2, 1, 2), (1, 3, 1)])
def test_gratis_transfers(vorher, gebraucht, danach):
    assert regeln.gratis_transfers(vorher, gebraucht) == danach


def test_transferkosten():
    alt = set(range(1, 16))
    k = regeln.transferkosten(alt, alt - {1, 2} | {21, 22}, [], gratis=1, unbegrenzt=False)
    assert k == {"anzahl": 2, "bezahlt": 1, "abzug": 4, "gratis_uebrig": 0}
    assert regeln.transferkosten(alt, alt - {1, 2} | {21, 22}, [], 1, unbegrenzt=True)["abzug"] == 0
    assert regeln.transferkosten(set(), alt, [], 0, False)["abzug"] == 0


def test_transferkosten_rueckkauf_hebt_auf():
    alt = set(range(2, 16)) | {21}                          # 1 -> 21 ist gespeichert
    bisher = [{"spieler_raus_id": 1, "spieler_rein_id": 21}]
    assert regeln.transferkosten(alt, set(range(1, 16)), bisher, 1, False)["anzahl"] == 0
    assert regeln.transferkosten(alt, alt - {21} | {22}, bisher, 1, False)["anzahl"] == 1


# Sportmonks-Statistik (FSL-18) --------------------------------------------------------------

def _aufgebot(typ=11, **werte):
    return {"lineups": [{"player_id": 7, "team_id": 3, "type_id": typ, "position_id": 25, "player_name": "Max Muster",
                         "details": [{"type": {"developer_name": k}, "data": {"value": v}} for k, v in werte.items()]}]}


def test_statistik_fehlende_werte_sind_null():
    z = spieler_statistik(_aufgebot(MINUTES_PLAYED=71, GOALS=1, RATING=7.3, FORMATION={"x": 1}), live=False)[0]
    assert (z["minuten"], z["tore"], z["gegentore"], z["position"]) == (71, 1, 0, "VE")
    assert spieler_statistik(_aufgebot(typ=12), live=False)[0]["minuten"] == 0


def test_gelb_rot_zaehlt_als_eine_rote():
    z = spieler_statistik(_aufgebot(MINUTES_PLAYED=24, YELLOWCARDS=1, YELLOWRED_CARDS=1), live=False)[0]
    assert (z["gelb"], z["rot"]) == (0, 1)


def test_live_startelf_ohne_minuten_ist_offen():
    assert spieler_statistik(_aufgebot(), live=True)[0]["minuten"] is None
    assert spieler_statistik(_aufgebot(typ=12), live=True)[0]["minuten"] == 0


# Rundenablauf (FSL-42, FSL-43) -----------------------------------------------------------------

D = datetime(2027, 1, 16, 15, 30, tzinfo=timezone.utc)


def spiel(status, stunden=1.5, id=1):
    return {"id": id, "status": status, "anpfiff": (D + timedelta(hours=stunden)).isoformat()}


def test_runde_laufend_provisorisch_final():
    zwei = [spiel("beendet"), spiel("beendet", 26)]          # letztes Spiel am 17.1. um 18:30 Schweizer Zeit
    assert auswerten.runden_status([spiel("beendet"), spiel("geplant", 26)], D, D + timedelta(hours=5)) == "laufend"
    assert auswerten.runden_status(zwei, D, D + timedelta(hours=30)) == "provisorisch"
    assert auswerten.runden_status(zwei, D, datetime(2027, 1, 18, 3, 59, tzinfo=timezone.utc)) == "provisorisch"
    assert auswerten.runden_status(zwei, D, datetime(2027, 1, 18, 4, 0, tzinfo=timezone.utc)) == "final"


def test_verschobenes_spiel_haelt_runde_provisorisch():
    viel_spaeter = D + timedelta(days=20)
    assert auswerten.runden_status([spiel("beendet"), spiel("verschoben")], D, viel_spaeter) == "provisorisch"
    assert auswerten.runden_status([spiel("beendet"), spiel("geplant", 24 * 40)], D, viel_spaeter) == "provisorisch"
    assert auswerten.runden_status([spiel("beendet"), spiel("abgesagt")], D, viel_spaeter) == "final"


def test_nachgespielt_unter_neuer_id_ersetzt_das_abgebrochene_spiel():
    alt = spiel("verschoben") | {"heim_verein_id": 1, "gast_verein_id": 2}
    neu = spiel("beendet", 24 * 30, id=9) | {"heim_verein_id": 1, "gast_verein_id": 2}
    spaeter = D + timedelta(days=40)
    assert auswerten.runden_status([alt, spiel("beendet", id=3)], D, spaeter) == "provisorisch"
    assert auswerten.runden_status([alt, neu], D, spaeter) == "final"


def test_auswechslung_vor_dem_gegentor_kostet_nichts():
    # 70 Minuten gespielt, bei 0:0 ausgewechselt, das Team verliert 0:1 in der 89. Minute
    raus = spieler_statistik(_aufgebot(MINUTES_PLAYED=70), live=False)[0]
    drin = spieler_statistik(_aufgebot(MINUTES_PLAYED=90, GOALS_CONCEDED=1), live=False)[0]
    assert spielerpunkte(raus, "VE")[0] == 6 and spielerpunkte(drin, "VE")[0] == 2


def test_preisliste_lesen():
    from app.admin import datei_text, preise_lesen
    text = "sportmonks_id;Spieler;Verein;Position;Preis\r\n7;Müller, Max;Thun;ST;5,5\r\n8;B;Thun;TH;\r\n9;C;Thun;TH;4\r\n"
    assert preise_lesen(datei_text(text.encode("cp1252"))) == preise_lesen(datei_text(text.encode("utf-8-sig"))) \
        == ([(7, 5.5), (9, 4.0)], [], [8])
    assert preise_lesen("7;5.5\n8,4")[0] == [(7, 5.5)]
    assert len(preise_lesen("sportmonks_id;Preis\n7;3\n8;5.55\n9;x\n10;nan\n11;4\n11;5")[1]) == 5
    assert preise_lesen("Name;Preis\nA;5")[1]


def test_nachholspiel_ist_nicht_offen():
    assert auswerten.spiel_offen(spiel("geplant", 26), D)
    assert not auswerten.spiel_offen(spiel("geplant", 24 * 40), D)
    assert auswerten.spiel_offen(spiel("live", 24 * 40), D)


def test_abzurufende_tage():
    jetzt = D + timedelta(days=30)
    alt_ohne, alt_mit, kommt = spiel("beendet", id=1), spiel("beendet", id=2), spiel("geplant", 24 * 40, id=3)
    assert auswerten.abzurufende_tage([alt_mit, kommt], {2}, jetzt) == []
    assert auswerten.abzurufende_tage([alt_ohne, alt_mit], {2}, jetzt) == [(date(2027, 1, 16), date(2027, 1, 16))]
    assert auswerten.abzurufende_tage([alt_mit], {2}, D + timedelta(days=2)) == [(date(2027, 1, 16), date(2027, 1, 16))]


# Sportmonks-Client: Wiederholung bei Fehlern (FSL-20, DAT-05) ------------------------------------

def _client(monkeypatch, tmp_path, antworten):
    monkeypatch.setattr(sportmonks, "CACHE", tmp_path)
    monkeypatch.setattr(sportmonks, "PAUSE_SEKUNDEN", 0)
    rest = iter(antworten)

    def handler(request):
        a = next(rest)
        if isinstance(a, Exception):
            raise a
        return httpx.Response(a, json={"data": [1]})
    sm = sportmonks.Sportmonks(token="x")
    sm._http = httpx.Client(transport=httpx.MockTransport(handler), base_url=sportmonks.BASE)
    return sm


def test_client_wiederholt_nach_netzfehler_und_429(monkeypatch, tmp_path):
    sm = _client(monkeypatch, tmp_path, [httpx.ConnectError("weg"), 429, 503, 200])
    assert sm.get("football/x") == {"data": [1]} and sm.calls == 4


@pytest.mark.parametrize("fehler", [httpx.ConnectError("weg"), 500])
def test_client_gibt_nach_vier_versuchen_auf(monkeypatch, tmp_path, fehler):
    sm = _client(monkeypatch, tmp_path, [fehler] * 4)
    with pytest.raises(sportmonks.SportmonksFehler):
        sm.get("football/x")
    assert not list(tmp_path.iterdir())                      # Fehler landen nicht im Cache
