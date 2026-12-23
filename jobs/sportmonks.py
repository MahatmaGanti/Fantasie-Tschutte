"""Sportmonks Football API v3: der einzige Ort, der Sportmonks kennt.

Jede erfolgreiche Antwort landet in .cache/sportmonks/ (gitignoriert). Ist die
Datei jünger als max_alter, kommt sie aus dem Cache statt von der API. So
sparen Entwicklung und wiederholte Läufe API-Calls. Der Token kommt aus
SPORTMONKS_API_TOKEN und geht nur in den Authorization-Header.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "sportmonks"
BASE = "https://api.sportmonks.com/v3/"

LIGA_SUPER_LEAGUE = 591

# Alles, was es für die Punkte einer Runde braucht (docs/sportmonks.md)
STATISTIK_INCLUDE = "participants;scores;lineups.details.type"


VERSUCHE = 4
PAUSE_SEKUNDEN = 5


class SportmonksFehler(RuntimeError):
    pass


class Sportmonks:
    def __init__(self, token: str | None = None, max_alter: timedelta | None = timedelta(hours=12),
                 nur_cache: bool = False):
        """max_alter=None: Cache gilt immer. nur_cache=True: nie die API rufen."""
        self.token = token or os.environ.get("SPORTMONKS_API_TOKEN")
        self.max_alter = max_alter
        self.nur_cache = nur_cache
        self.calls = 0
        self._http = None

    # Cache -------------------------------------------------------------------

    @staticmethod
    def cache_datei(pfad: str, params: dict) -> Path:
        key = pfad + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        slug = "".join(c if c.isalnum() else "_" for c in pfad)[:60]
        return CACHE / f"{slug}__{hashlib.sha1(key.encode()).hexdigest()[:10]}.json"

    def _aus_cache(self, datei: Path) -> dict | None:
        if not datei.exists():
            return None
        if not self.nur_cache and self.max_alter is not None:
            if time.time() - datei.stat().st_mtime > self.max_alter.total_seconds():
                return None
        return json.loads(datei.read_text(encoding="utf-8"))["body"]

    # HTTP --------------------------------------------------------------------

    def get(self, pfad: str, params: dict | None = None) -> dict:
        params = {k: str(v) for k, v in (params or {}).items()}
        datei = self.cache_datei(pfad, params)
        body = self._aus_cache(datei)
        if body is not None:
            return body
        if self.nur_cache:
            raise SportmonksFehler(f"Nicht im Cache: {pfad} {params}")
        if not self.token:
            raise SportmonksFehler("SPORTMONKS_API_TOKEN fehlt")
        if self._http is None:
            self._http = httpx.Client(base_url=BASE, headers={"Authorization": self.token}, timeout=60)
        # Netzfehler, 429 und 5xx sind meist vorübergehend: mit wachsender Pause wiederholen (DAT-05)
        for versuch in range(VERSUCHE):
            letzter = versuch == VERSUCHE - 1
            self.calls += 1
            try:
                r = self._http.get(pfad, params=params)
            except httpx.TransportError as e:
                if letzter:
                    raise SportmonksFehler(f"Sportmonks nicht erreichbar ({type(e).__name__}): {pfad}") from e
            else:
                if letzter or not (r.status_code == 429 or r.status_code >= 500):
                    break
            time.sleep(PAUSE_SEKUNDEN * 2 ** versuch)
        try:
            body = r.json()
        except ValueError as e:
            raise SportmonksFehler(f"HTTP {r.status_code} {pfad}: Antwort ist kein JSON") from e
        if r.status_code != 200:
            # Fehler nicht cachen
            raise SportmonksFehler(f"HTTP {r.status_code} {pfad}: {json.dumps(body)[:300]}")
        CACHE.mkdir(parents=True, exist_ok=True)
        datei.write_text(json.dumps({"path": pfad, "params": params, "status": r.status_code, "body": body},
                                    ensure_ascii=False), encoding="utf-8")
        return body

    def alle(self, pfad: str, params: dict | None = None) -> list:
        """Alle Seiten einer paginierten Antwort."""
        params = dict(params or {})
        params.setdefault("per_page", 50)
        daten, seite = [], 1
        while True:
            body = self.get(pfad, {**params, "page": seite})
            teil = body.get("data") or []
            daten.extend(teil if isinstance(teil, list) else [teil])
            if not (body.get("pagination") or {}).get("has_more"):
                return daten
            seite += 1

    # Fachliche Abfragen ------------------------------------------------------

    def aktuelle_saison(self, liga_id: int = LIGA_SUPER_LEAGUE) -> dict:
        return self.get(f"football/leagues/{liga_id}", {"include": "currentSeason"})["data"]["currentseason"]

    def vereine(self, saison_id: int) -> list:
        return self.alle(f"football/teams/seasons/{saison_id}")

    def kader(self, saison_id: int, verein_id: int) -> list:
        return self.get(f"football/squads/seasons/{saison_id}/teams/{verein_id}",
                        {"include": "player"})["data"]

    def spielplan(self, saison_id: int) -> list:
        """Stages mit Runden und Spielen der Saison."""
        return self.get(f"football/schedules/seasons/{saison_id}")["data"]

    def ausfaelle(self, verein_id: int) -> list:
        return self.get(f"football/teams/{verein_id}", {"include": "sidelined.type"})["data"].get("sidelined") or []

    def spiele_mit_statistik(self, von: date, bis: date, liga_id: int = LIGA_SUPER_LEAGUE) -> list:
        """Alle Spiele der Liga in einem Zeitraum (max. 100 Tage) mit Resultat und Spielerstatistik."""
        return self.alle(f"football/fixtures/between/{von.isoformat()}/{bis.isoformat()}",
                         {"filters": f"fixtureLeagues:{liga_id}", "include": STATISTIK_INCLUDE})
