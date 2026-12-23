"""Sportmonks-Probe fuer die Schweizer Super League.

Ruft wenige Endpunkte der Sportmonks Football API v3 ab und speichert jede
Antwort in .cache/sportmonks/ (gitignoriert). Liegt eine Antwort schon im
Cache, wird kein API-Call gemacht. So bleiben die 3000 Calls pro Monat
geschont, und die Auswertung laeuft danach rein lokal.

Der Token kommt aus SPORTMONKS_API_TOKEN in der .env und wird nur im
Authorization-Header verschickt, nie ausgegeben oder gespeichert.

Aufruf:
    python scripts/sportmonks_probe.py get <pfad> [key=value ...]
    python scripts/sportmonks_probe.py report <fixture_id>
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "sportmonks"
BASE = "https://api.sportmonks.com/v3/"


def cache_file(path: str, params: dict) -> Path:
    key = path + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    slug = "".join(c if c.isalnum() else "_" for c in path)[:60]
    return CACHE / f"{slug}__{hashlib.sha1(key.encode()).hexdigest()[:10]}.json"


def get(path: str, params: dict | None = None, offline: bool = False) -> dict:
    """GET mit Cache. offline=True wirft, statt die API zu rufen."""
    params = params or {}
    f = cache_file(path, params)
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))["body"]
    if offline:
        raise FileNotFoundError(f"Nicht im Cache: {path} {params}")
    load_dotenv(ROOT / ".env")
    token = os.environ.get("SPORTMONKS_API_TOKEN")
    if not token:
        sys.exit("SPORTMONKS_API_TOKEN fehlt in .env")
    r = httpx.get(BASE + path, params=params,
                  headers={"Authorization": token}, timeout=30)
    body = r.json()
    if r.status_code != 200:
        # Fehler nicht cachen, sonst bleibt ein falscher Aufruf "haengen".
        print(f"[API] {r.status_code} {path}: {json.dumps(body)[:500]}", file=sys.stderr)
        return body
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"path": path, "params": params,
                             "status": r.status_code, "body": body},
                            ensure_ascii=False, indent=1), encoding="utf-8")
    rl = body.get("rate_limit") if isinstance(body, dict) else None
    print(f"[API] {r.status_code} {path} -> {f.name} rate_limit={rl}",
          file=sys.stderr)
    return body


# Includes, die fuer die Fantasy-Punkte relevant sind.
FIXTURE_INCLUDES = ";".join([
    "participants", "state", "scores", "events.type",
    "lineups.details.type", "lineups.position", "statistics.type",
    "sidelined.sideline", "formations",
])


def report(fixture_id: str) -> None:
    """Wertet ein gecachtes Fixture aus, ohne API-Call."""
    body = get(f"football/fixtures/{fixture_id}",
               {"include": FIXTURE_INCLUDES}, offline=True)
    fx = body["data"]
    print(f"{fx['name']}  {fx['starting_at']}  state={fx.get('state', {}).get('developer_name')}")
    print("\nEvent-Typen:")
    for name, n in Counter(e["type"]["developer_name"] for e in fx.get("events", [])
                           if e.get("type")).most_common():
        print(f"  {n:3}x {name}")
    print("\nSpielerstatistik-Typen (lineups.details):")
    types = Counter()
    for lu in fx.get("lineups", []):
        for d in lu.get("details", []):
            if d.get("type"):
                types[d["type"]["developer_name"]] += 1
    for name, n in sorted(types.items()):
        print(f"  {n:3}x {name}")
    print(f"\nLineups: {len(fx.get('lineups', []))}, Sidelined: {len(fx.get('sidelined', []))}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, arg, *rest = sys.argv[1:]
    if cmd == "get":
        params = dict(kv.split("=", 1) for kv in rest)
        out = get(arg, params)
        print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])
    elif cmd == "report":
        report(arg)
