"""Tests für die Supabase-Migrationen mit einem lokalen Postgres.

Start: TEST_DATABASE_URL=postgresql://postgres@localhost:5432/postgres pytest tests/db
Ohne TEST_DATABASE_URL werden die Tests übersprungen. Die Tests legen eigene
Datenbanken an (m2_vorlage, m2_test) und bilden Supabase mit tests/db/supabase_stub.sql nach.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
STUB = Path(__file__).with_name("supabase_stub.sql")
BASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(not BASE_URL, reason="TEST_DATABASE_URL fehlt")


def _url(dbname):
    return psycopg.conninfo.make_conninfo(BASE_URL, dbname=dbname)


@pytest.fixture(scope="session")
def vorlage():
    with psycopg.connect(BASE_URL, autocommit=True) as c:
        c.execute("drop database if exists m2_test")
        c.execute("drop database if exists m2_vorlage")
        for rolle in ("anon", "authenticated", "service_role"):
            c.execute(f"drop role if exists {rolle}")
        c.execute("create database m2_vorlage")
    with psycopg.connect(_url("m2_vorlage"), autocommit=True) as c:
        c.execute(STUB.read_text())
        for f in MIGRATIONS:
            c.execute(f.read_text())
    return "m2_vorlage"


class Db:
    """Verbindung mit Rollenwechsel wie bei Supabase."""

    def __init__(self, conn):
        self.conn = conn

    def als_postgres(self):
        self.conn.execute("reset role")
        self.conn.execute("select set_config('request.jwt.claims', '', false)")

    def als_anon(self):
        self.als_postgres()
        self.conn.execute("set role anon")

    def als_service(self):
        self.als_postgres()
        self.conn.execute("set role service_role")

    def als(self, user_id, admin=False):
        self.als_postgres()
        claims = {"sub": str(user_id), "role": "authenticated"}
        if admin:
            claims["app_metadata"] = {"rolle": "admin"}
        self.conn.execute("select set_config('request.jwt.claims', %s, false)", [json.dumps(claims)])
        self.conn.execute("set role authenticated")

    def wert(self, sql, params=None):
        row = self.conn.execute(sql, params).fetchone()
        return None if row is None else row[0]

    def zeilen(self, sql, params=None):
        return self.conn.execute(sql, params).fetchall()


@pytest.fixture
def db(vorlage):
    with psycopg.connect(BASE_URL, autocommit=True) as c:
        c.execute("drop database if exists m2_test")
        c.execute(f"create database m2_test template {vorlage}")
    conn = psycopg.connect(_url("m2_test"), autocommit=True)
    yield Db(conn)
    conn.close()


@pytest.fixture
def welt(db):
    """Saison mit 12 Vereinen à 15 Spielern und den Runden 1 bis 4.

    Runde 1 ist vorbei, Runde 2 ist offen (Deadline morgen), Runden 3 und 4 folgen.
    Alle Spieler kosten 5.0 Mio., ausser wo ein Test es ändert.
    """
    db.als_postgres()
    w = {"vereine": [], "spieler": {}, "runden": {}, "users": {}}
    saison = db.wert("insert into saison (name, aktiv) values ('2026/27', true) returning id")
    for nr, tage in ((1, -3), (2, 1), (3, 8), (4, 15)):
        w["runden"][nr] = db.wert(
            "insert into spielrunde (saison_id, nummer) values (%s, %s) returning id", [saison, nr]
        )
    for i in range(12):
        vid = db.wert(
            "insert into verein (name, kuerzel) values (%s, %s) returning id", [f"Verein {i}", f"V{i:02d}"]
        )
        w["vereine"].append(vid)
        for pos, n in (("TH", 2), ("VE", 5), ("MF", 5), ("ST", 3)):
            for k in range(n):
                sid = db.wert(
                    "insert into spieler (verein_id, anzeigename, position, preis, geburtsdatum) "
                    "values (%s, %s, %s, 5.0, date '2000-01-01') returning id",
                    [vid, f"{pos}{k} V{i}", pos],
                )
                w["spieler"].setdefault((i, pos), []).append(sid)
    # Je Runde 6 Spiele, Anpfiff gestaffelt; der Trigger setzt die Deadline
    for nr, tage in ((1, -3), (2, 1), (3, 8), (4, 15)):
        for g in range(6):
            db.conn.execute(
                "insert into spiel (spielrunde_id, heim_verein_id, gast_verein_id, anpfiff) "
                "values (%s, %s, %s, now() + make_interval(days => %s, hours => %s))",
                [w["runden"][nr], w["vereine"][2 * g], w["vereine"][2 * g + 1], tage, 2 + g],
            )
    for name in ("anna", "beat", "carla"):
        uid = uuid.uuid4()
        db.conn.execute("insert into auth.users (id) values (%s)", [uid])
        w["users"][name] = uid
    return w


def kader_von_vereinen(w, plan):
    """plan: Liste von (verein_index, position, anzahl) -> Spieler-IDs."""
    ids = []
    belegt = {}
    for v, pos, n in plan:
        start = belegt.get((v, pos), 0)
        ids += w["spieler"][(v, pos)][start:start + n]
        belegt[(v, pos)] = start + n
    return ids


# 2 TH, 5 VE, 5 MF, 3 ST, max. 2 pro Verein
STANDARD = [
    (0, "TH", 1), (1, "TH", 1),
    (2, "VE", 1), (3, "VE", 1), (4, "VE", 1), (5, "VE", 1), (6, "VE", 1),
    (7, "MF", 1), (8, "MF", 1), (9, "MF", 1), (10, "MF", 1), (11, "MF", 1),
    (0, "ST", 1), (1, "ST", 1), (2, "ST", 1),
]


@pytest.fixture
def standard_kader(welt):
    return kader_von_vereinen(welt, STANDARD)
