"""Tests für fantasy/: Zeit, Kader- und Aufstellungsregeln, Punkte."""

from datetime import datetime, timezone

import pytest

from fantasy import punkte, regeln, zeit


# Zeit und Deadline (RB-12, AUF-06, FSL-34) -------------------------------------

def test_datumsformat_schweiz():
    assert zeit.formatieren("2027-01-16T15:30:00+00:00") == "16.01.2027 16:30"
    assert zeit.formatieren("2027-01-16T15:30:00+00:00", zeit.DATUM_KURZ + " " + zeit.ZEIT, wochentag=True) == "Sa 16.01. 16:30"
    assert zeit.formatieren(None) == "offen"


def test_deadline_90_minuten_vor_erstem_anpfiff():
    anpfiffe = [datetime(2027, 2, 6, 17, 30, tzinfo=timezone.utc), datetime(2027, 2, 6, 15, 0, tzinfo=timezone.utc)]
    assert zeit.deadline(anpfiffe) == datetime(2027, 2, 6, 13, 30, tzinfo=timezone.utc)
    assert zeit.deadline([]) is None


@pytest.mark.parametrize("anpfiff_utc, anzeige", [
    # Letzter Samstag im März: Umstellung auf Sommerzeit am 28.3.2027 um 02:00
    (datetime(2027, 3, 27, 17, 0, tzinfo=timezone.utc), "27.03.2027 16:30"),   # noch Winterzeit (UTC+1)
    (datetime(2027, 3, 28, 13, 0, tzinfo=timezone.utc), "28.03.2027 13:30"),   # schon Sommerzeit (UTC+2)
    # Rückstellung am 31.10.2027 um 03:00
    (datetime(2027, 10, 30, 16, 0, tzinfo=timezone.utc), "30.10.2027 16:30"),  # Sommerzeit
    (datetime(2027, 10, 31, 14, 0, tzinfo=timezone.utc), "31.10.2027 13:30"),  # Winterzeit
])
def test_deadline_ueber_zeitumstellung(anpfiff_utc, anzeige):
    assert zeit.formatieren(zeit.deadline([anpfiff_utc])) == anzeige


def test_deadline_in_der_umstellungsnacht():
    # Anpfiff 03:30 Schweizer Sommerzeit am 28.3.2027 = 01:30 UTC; Deadline 00:00 UTC = 01:00 Winterzeit
    d = zeit.deadline([datetime(2027, 3, 28, 1, 30, tzinfo=timezone.utc)])
    assert zeit.formatieren(d) == "28.03.2027 01:00"


def test_deadline_vorbei():
    d = "2027-01-16T15:30:00+00:00"
    assert not zeit.deadline_vorbei(d, datetime(2027, 1, 16, 15, 29, 59, tzinfo=timezone.utc))
    assert zeit.deadline_vorbei(d, datetime(2027, 1, 16, 15, 30, tzinfo=timezone.utc))
    assert zeit.deadline_vorbei(None)


# Kaderregeln (KAD-02 bis KAD-05) ------------------------------------------------

def _kader(preis=5.0):
    ids = iter(range(1, 100))
    verein = iter(v for v in range(1, 20) for _ in range(3))   # je 3 pro Verein
    return [{"id": next(ids), "position": p, "preis": preis, "verein_id": next(verein), "verein": "V"}
            for p, n in regeln.KADER_SOLL.items() for _ in range(n)]


def test_gueltiges_kader():
    assert regeln.kader_fehler(_kader()) == []
    assert regeln.kaderwert(_kader()) == 75.0


def test_falsche_positionen():
    k = _kader()
    k[0]["position"] = "ST"
    assert regeln.kader_fehler(k) == ["Ein Kader braucht 2 TH, 5 VE, 5 MF und 3 ST. Jetzt: 1 TH statt 2, 4 ST statt 3."]


def test_zu_wenige_spieler():
    assert "genau 15 Spieler, jetzt sind es 14" in regeln.kader_fehler(_kader()[:14])[0]


def test_vierter_spieler_eines_vereins():
    k = _kader()
    k[3]["verein_id"] = k[0]["verein_id"]
    assert regeln.kader_fehler(k) == ["Maximal 3 Spieler pro Verein. Von V wären es 4."]


def test_vierter_nach_vereinswechsel_erlaubt_ohne_zugang():
    k = _kader()
    k[3]["verein_id"] = k[0]["verein_id"]
    assert regeln.kader_fehler(k, neu_ids={k[10]["id"]}) == []


def test_budget():
    assert regeln.kader_fehler(_kader(6.7)) == ["Das Kader kostet 100.5 Mio., das Budget ist 100 Mio."]
    k = _kader(6.6)
    assert regeln.kader_fehler(k) == []


def test_spieler_ohne_preis():
    k = _kader()
    k[0] |= {"preis": None, "anzeigename": "Max"}
    assert regeln.kader_fehler(k) == ["Nicht kaufbar: Max."]


# Aufstellung (AUF-01 bis AUF-03) -------------------------------------------------

def _aufstellung():
    k = _kader()
    th, ve, mf, st = k[0:2], k[2:7], k[7:12], k[12:15]
    return [th[0], *ve[:4], *mf[:4], *st[:2]], [th[1], ve[4], mf[4], st[2]]


def test_gueltige_aufstellung():
    elf, bank = _aufstellung()
    assert regeln.formation(elf) == "4-4-2"
    assert regeln.aufstellung_fehler(elf, bank, elf[5]["id"], elf[6]["id"]) == []


def test_formation_und_captain_fehler():
    elf, bank = _aufstellung()
    elf[1], bank[1] = bank[1], elf[1]          # VE raus, VE rein: ok
    assert regeln.aufstellung_fehler(elf, bank, elf[5]["id"], elf[6]["id"]) == []
    elf[0], bank[0] = bank[0], elf[0]          # TH bleibt 1
    elf[10], bank[3] = bank[3], elf[10]        # ST gegen ST
    zwei_th = elf[:10] + [bank[0]]
    fehler = regeln.aufstellung_fehler(zwei_th, bank, elf[5]["id"], elf[5]["id"])
    assert "In der Startelf steht genau 1 Torhüter." in fehler
    assert "Bestimme einen Captain und einen anderen Spieler als Vize-Captain." in fehler


def test_captain_auf_der_bank():
    elf, bank = _aufstellung()
    assert regeln.aufstellung_fehler(elf, bank, bank[1]["id"], elf[3]["id"]) == [
        "Captain und Vize-Captain müssen in der Startelf stehen."]


def test_mindestens_3_verteidiger_und_1_stuermer():
    elf, bank = _aufstellung()
    ohne_st = [s for s in elf if s["position"] != "ST"] + [bank[2], bank[1]]
    fehler = regeln.aufstellung_fehler(ohne_st, bank, ohne_st[1]["id"], ohne_st[2]["id"])
    assert "In der Startelf steht mindestens 1 Stürmer." in fehler


def test_verfuegbare_chips():
    eingesetzt = [{"chip": "wildcard", "haelfte": 1}, {"chip": "bench_boost", "haelfte": 2}]
    assert regeln.verfuegbare_chips(eingesetzt, 1) == {"wildcard": False, "free_hit": True,
                                                       "triple_captain": True, "bench_boost": True}
    assert regeln.verfuegbare_chips(eingesetzt, 2)["wildcard"] is True


# Punkte (PKT-01, PKT-05) ---------------------------------------------------------

VOLL = {"minuten": 90, "tore": 0, "assists": 0, "paraden": 0, "penalty_gehalten": 0, "penalty_verschossen": 0,
        "gelb": 0, "rot": 0, "eigentore": 0, "gegentore": 0}


def test_verteidiger_zu_null_mit_tor():
    p, detail, voll = punkte.spielerpunkte(VOLL | {"tore": 1}, "VE")
    assert (p, voll) == (12, True)
    assert detail == {"minuten": 2, "tor": 6, "zu_null": 4}


def test_torhueter_paraden_und_gegentore():
    p, detail, _ = punkte.spielerpunkte(VOLL | {"paraden": 7, "gegentore": 3}, "TH")
    assert detail == {"minuten": 2, "paraden": 2, "gegentore": -1}
    assert p == 3


def test_stuermer_kurz_eingewechselt_mit_gelb():
    p, detail, _ = punkte.spielerpunkte(VOLL | {"minuten": 20, "gelb": 1, "gegentore": 2}, "ST")
    assert detail == {"minuten": 1, "gelb": -1}
    assert p == 0


def test_kein_einsatz_und_fehlende_werte():
    assert punkte.spielerpunkte(VOLL | {"minuten": 0}, "MF") == (0, {}, True)
    p, detail, voll = punkte.spielerpunkte({"minuten": 70, "tore": 1}, "MF")
    assert (p, voll) == (7, False)


def test_regeln_aus_tabelle():
    r = punkte.regeln_aus_tabelle([{"aktion": "tor", "position": "ST", "punkte": 5, "pro_anzahl": 1},
                                   {"aktion": "minuten_ab_60", "position": "ST", "punkte": 2, "pro_anzahl": 1}])
    assert punkte.spielerpunkte({"minuten": 90, "tore": 2}, "ST", r)[0] == 12
