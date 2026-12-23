"""Kleine Supabase-Nachbildung für Tests und Entwicklung ohne Internet.

Startet PostgREST (gleiches Programm wie bei Supabase) vor einem lokalen Postgres und
davor ein winziges Gateway, das Login und API-Keys nachbildet. So laufen Web-App und
Jobs unverändert gegen echte Tabellen, RLS und Datenbankfunktionen.
Nur für Tests: Passwörter liegen im Speicher, Schlüssel sind fest.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PUBLISHABLE = "sb_publishable_lokal"
SECRET = "sb_secret_lokal"
JWT_SECRET = "nur-fuer-lokale-tests-0123456789abcdef"


def postgrest_programm() -> str | None:
    return os.environ.get("POSTGREST_BIN") or shutil.which("postgrest")


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt(claims: dict) -> str:
    teil = _b64(b'{"alg":"HS256","typ":"JWT"}') + "." + _b64(json.dumps(claims).encode())
    return teil + "." + _b64(hmac.new(JWT_SECRET.encode(), teil.encode(), hashlib.sha256).digest())


def claims_aus(token: str) -> dict:
    p = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))


class SupabaseLokal:
    def __init__(self, db_url: str, port: int | None = None):
        self.db_url = db_url
        self.port = port or freier_port()
        self.rest_port = freier_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.nutzer: dict[str, dict] = {}       # E-Mail -> {id, passwort, admin}

    # Start und Stopp ---------------------------------------------------------

    def start(self) -> "SupabaseLokal":
        env = os.environ | {"PGRST_DB_URI": self.db_url, "PGRST_DB_SCHEMAS": "public", "PGRST_DB_ANON_ROLE": "anon",
                            "PGRST_JWT_SECRET": JWT_SECRET, "PGRST_SERVER_PORT": str(self.rest_port),
                            "PGRST_SERVER_HOST": "127.0.0.1", "PGRST_DB_MAX_ROWS": "1000", "PGRST_LOG_LEVEL": "crit"}
        self.prozess = subprocess.Popen([postgrest_programm()], env=env, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.rest_port}/saison?limit=1", timeout=1).read()
                break
            except (urllib.error.URLError, OSError):
                time.sleep(.1)
        else:
            raise RuntimeError("PostgREST startet nicht")
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), self._handler())
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stopp(self):
        self.server.shutdown()
        self.server.server_close()
        self.prozess.terminate()
        self.prozess.wait(10)

    # Nutzer ------------------------------------------------------------------

    def _sql(self, sql, params=()):
        import psycopg
        with psycopg.connect(self.db_url, autocommit=True) as c:
            cur = c.execute(sql, params)
            return cur.fetchall() if cur.description else None

    def nutzer_anlegen(self, email: str, passwort: str = "Passwort1", admin: bool = False) -> str:
        uid = str(uuid.uuid4())
        self._sql("insert into auth.users (id, email) values (%s, %s)", [uid, email])
        self.nutzer[email] = {"id": uid, "passwort": passwort, "admin": admin}
        return uid

    def _user(self, email: str) -> dict:
        n = self.nutzer[email]
        jetzt = "2026-12-20T10:00:00Z"
        return {"id": n["id"], "aud": "authenticated", "role": "authenticated", "email": email,
                "app_metadata": {"provider": "email"} | ({"rolle": "admin"} if n["admin"] else {}),
                "user_metadata": {}, "identities": None, "created_at": jetzt, "updated_at": jetzt}

    def _session(self, email: str) -> dict:
        user = self._user(email)
        ende = int(time.time()) + 3600
        token = jwt({"sub": user["id"], "role": "authenticated", "email": email, "exp": ende,
                     "app_metadata": user["app_metadata"]})
        return {"access_token": token, "refresh_token": email, "token_type": "bearer", "expires_in": 3600,
                "expires_at": ende, "user": user}

    # HTTP --------------------------------------------------------------------

    def _handler(self):
        welt = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def antwort(self, status, body=b"", kopf=()):
                if not isinstance(body, bytes):
                    body = json.dumps(body).encode()
                    kopf = [("Content-Type", "application/json")]
                self.send_response(status)
                for k, v in kopf:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def fehler(self, status, code):
                self.antwort(status, {"code": status, "error_code": code, "msg": code})

            def auth(self, pfad, body):
                d = json.loads(body or b"{}")
                if pfad == "/token":
                    email = d.get("email") or d.get("refresh_token")
                    n = welt.nutzer.get(email)
                    if not n or ("password" in d and d["password"] != n["passwort"]):
                        return self.fehler(400, "invalid_credentials")
                    return self.antwort(200, welt._session(email))
                if pfad == "/signup":
                    if d["email"] in welt.nutzer:
                        return self.fehler(422, "user_already_exists")
                    welt.nutzer_anlegen(d["email"], d["password"])
                    return self.antwort(200, welt._session(d["email"]))
                if pfad == "/user":
                    try:
                        email = claims_aus(self.headers["Authorization"].split()[1])["email"]
                    except (KeyError, IndexError, ValueError):
                        return self.fehler(401, "bad_jwt")
                    if email not in welt.nutzer or not welt._sql("select 1 from auth.users where email = %s", [email]):
                        return self.fehler(403, "user_not_found")
                    return self.antwort(200, welt._user(email))
                return self.antwort(200, {})

            def alles(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                pfad = self.path
                if pfad.startswith("/auth/v1"):
                    return self.auth(pfad[8:].split("?")[0], body)
                if not pfad.startswith("/rest/v1"):
                    return self.fehler(404, "not_found")
                weiter = {k: v for k, v in self.headers.items()
                          if k.lower() in ("prefer", "range", "range-unit", "accept", "content-type",
                                           "accept-profile", "content-profile")}
                token = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
                if token == SECRET:
                    token = jwt({"role": "service_role", "exp": int(time.time()) + 600})
                if token.count(".") == 2:
                    weiter["Authorization"] = "Bearer " + token
                req = urllib.request.Request(f"http://127.0.0.1:{welt.rest_port}{pfad[8:]}", data=body or None,
                                             headers=weiter, method=self.command)
                try:
                    r = urllib.request.urlopen(req, timeout=60)
                except urllib.error.HTTPError as e:
                    r = e
                kopf = [(k, v) for k, v in r.headers.items() if k.lower() in ("content-type", "content-range")]
                self.antwort(r.status, r.read(), kopf)

            do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = do_HEAD = alles

        return Handler
