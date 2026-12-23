"""Gemeinsames der Jobs: Verbindung mit dem Secret Key, seitenweises Lesen, Laufprotokoll."""

from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime, timezone

SEITE = 1000          # Supabase liefert höchstens 1000 Zeilen pro Abfrage


def verbinden():
    """Client mit Secret Key (umgeht RLS). None, wenn der Key fehlt."""
    key = os.environ.get("SUPABASE_SECRET_KEY")
    if not key:
        return None
    from supabase import create_client
    return create_client(os.environ["SUPABASE_URL"], key)


def alle(abfrage) -> list[dict]:
    """Alle Zeilen einer sortierten Abfrage. abfrage: Funktion, die jedes Mal eine neue Abfrage baut."""
    zeilen, start = [], 0
    while True:
        teil = abfrage().range(start, start + SEITE - 1).execute().data
        zeilen += teil
        if len(teil) < SEITE:
            return zeilen
        start += SEITE


def stueckweise(liste: list, n: int = 500):
    for i in range(0, len(liste), n):
        yield liste[i:i + n]


def _jetzt() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def lauf(db, typ: str, runde_id: int | None = None):
    """Protokolliert einen Lauf in import_lauf, auch wenn er scheitert (DAT-05).

    Der Block kann in das dict «details» und «meldung» schreiben.
    """
    zeile = db.table("import_lauf").insert({"typ": typ, "spielrunde_id": runde_id}).execute().data[0]
    info: dict = {"details": {}, "meldung": None}
    try:
        yield info
    except BaseException as e:
        db.table("import_lauf").update({"status": "fehler", "meldung": f"{type(e).__name__}: {e}"[:1000],
                                        "beendet_am": _jetzt()}).eq("id", zeile["id"]).execute()
        raise
    db.table("import_lauf").update({"status": "ok", "details": info["details"],
                                    "meldung": (info["meldung"] or "")[:1000] or None,
                                    "beendet_am": _jetzt()}).eq("id", zeile["id"]).execute()
