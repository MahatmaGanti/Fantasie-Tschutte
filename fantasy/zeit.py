"""Zeitzone und Datumsformate an einem Ort (RB-12).

Gespeichert wird in UTC, angezeigt in Europe/Zurich. Sommer- und Winterzeit
übernimmt zoneinfo.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Zurich")
DATUM = "%d.%m.%Y"            # TT.MM.JJJJ
DATUM_KURZ = "%d.%m."
ZEIT = "%H:%M"
DATUM_ZEIT = f"{DATUM} {ZEIT}"
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

DEADLINE_VOR_ANPFIFF = timedelta(minutes=90)   # AUF-06


def lokal(wert: str | datetime | None) -> datetime | None:
    """ISO-Text oder datetime (mit Zeitzone) in Schweizer Zeit."""
    if wert is None or wert == "":
        return None
    if isinstance(wert, str):
        wert = datetime.fromisoformat(wert.replace("Z", "+00:00"))
    if wert.tzinfo is None:
        raise ValueError("Zeitpunkt ohne Zeitzone")
    return wert.astimezone(ZONE)


def formatieren(wert, format: str = DATUM_ZEIT, wochentag: bool = False) -> str:
    t = lokal(wert)
    if t is None:
        return "offen"
    text = t.strftime(format)
    return f"{WOCHENTAGE[t.weekday()]} {text}" if wochentag else text


def deadline(anpfiffe: list[datetime]) -> datetime | None:
    """Deadline einer Runde: erster Anpfiff minus 90 Minuten (in UTC)."""
    if not anpfiffe:
        return None
    return (min(anpfiffe) - DEADLINE_VOR_ANPFIFF).astimezone(timezone.utc)


def deadline_vorbei(deadline_utc: datetime | str | None, jetzt: datetime | None = None) -> bool:
    if deadline_utc is None:
        return True
    d = lokal(deadline_utc)
    return (jetzt or datetime.now(timezone.utc)) >= d
