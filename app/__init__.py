import os
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from flask import Flask, abort, render_template, request
from postgrest.exceptions import APIError

from fantasy import zeit
from fantasy.punkte import DETAIL_NAMEN
from fantasy.regeln import CHIP_TEXT, CHIPS


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    app.config["SECRET_KEY"] = os.environ["FLASK_SECRET_KEY"]
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    # Gehostet (Render) nur über HTTPS
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("RENDER") == "true"
    app.config["PREFERRED_URL_SCHEME"] = "https" if os.environ.get("RENDER") == "true" else "http"
    if os.environ.get("RENDER") == "true":
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

    from . import daten
    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .info import bp as info_bp
    from .konto import bp as konto_bp
    from .ranglisten import bp as ranglisten_bp
    from .main import bp as main_bp
    from .punkte import bp as punkte_bp
    from .spielplan import bp as spielplan_bp
    from .spieler import bp as spieler_bp
    from .team import bp as team_bp
    from .transfers import bp as transfers_bp

    for bp in (auth_bp, main_bp, spieler_bp, team_bp, transfers_bp, spielplan_bp, ranglisten_bp,
               punkte_bp, konto_bp, info_bp, admin_bp):
        app.register_blueprint(bp)

    @app.template_filter("zeit")
    def zeit_filter(iso, format=zeit.DATUM_KURZ + " " + zeit.ZEIT):
        """Kurz mit Wochentag, z. B. «Sa 16.01. 16:30» (Europe/Zurich)."""
        return zeit.formatieren(iso, format, wochentag=True)

    @app.template_filter("datum")
    def datum_filter(iso, format=zeit.DATUM_ZEIT):
        """Voll, z. B. «16.01.2027 16:30»."""
        return zeit.formatieren(iso, format)

    @app.template_filter("tag")
    def tag_filter(iso_datum):
        """'2026-12-21' -> '21.12.2026'"""
        if not iso_datum:
            return ""
        j, m, d = str(iso_datum)[:10].split("-")
        return f"{d}.{m}.{j}"

    @app.before_request
    def nur_eigene_formulare():
        """Schutz vor CSRF: Änderungen nur von Seiten dieser App (zusätzlich zu SameSite=Lax)."""
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return
        herkunft = request.headers.get("Origin")
        if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none") \
                or (herkunft and urlsplit(herkunft).netloc != request.host):
            abort(403)

    @app.after_request
    def sicherheitskopf(antwort):
        antwort.headers.setdefault("X-Content-Type-Options", "nosniff")
        antwort.headers.setdefault("Referrer-Policy", "same-origin")
        antwort.headers.setdefault("Content-Security-Policy",
                                   "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                                   "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if app.config["SESSION_COOKIE_SECURE"]:
            antwort.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if request.endpoint == "static":
            # Adressen enthalten die Version (statisch()), darum lange zwischenspeichern
            antwort.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.args.get("v") \
                else "public, max-age=3600"
        elif "Cache-Control" not in antwort.headers:
            antwort.headers["Cache-Control"] = "private, no-cache"
        return antwort

    def fehlerseite(titel, text, code):
        return render_template("fehler.html", titel=titel, text=text), code

    @app.errorhandler(403)
    def kein_zugriff(_):
        return fehlerseite("Kein Zugriff", "Diese Seite ist nicht für dich freigegeben.", 403)

    @app.errorhandler(404)
    def nicht_gefunden(_):
        return fehlerseite("Nicht gefunden", "Diese Seite gibt es nicht (mehr).", 404)

    @app.errorhandler(500)
    def unerwartet(_):
        return fehlerseite("Da ging etwas schief", "Der Fehler liegt bei uns. Bitte versuch es gleich nochmals.", 500)

    @app.errorhandler(httpx.HTTPError)
    @app.errorhandler(APIError)
    def datenbank_weg(e):
        app.logger.error("Supabase: %s: %s", type(e).__name__, getattr(e, "message", None) or e)
        return fehlerseite("Kurze Pause", "Die Datenbank antwortet gerade nicht. Bitte versuch es in einer Minute nochmals.", 503)

    @app.route("/gesund")
    def gesund():
        """Für den Health Check von Render: prüft nur die App, nicht die Datenbank."""
        return "ok"

    def statisch(datei: str) -> str:
        """URL einer statischen Datei mit Version, damit Browser nach einem Deploy neu laden."""
        from flask import url_for
        stand = int(os.stat(os.path.join(app.static_folder, datei)).st_mtime)
        return url_for("static", filename=datei, v=stand)

    @app.template_filter("mio")
    def mio_filter(wert):
        return "–" if wert is None else f"{float(wert):.1f}"

    @app.context_processor
    def nutzer():
        from .supabase_client import current_user
        return {"user": current_user(), "ist_admin": daten.ist_admin(), "saison": daten.saison()}

    app.jinja_env.globals.update(farben=daten.farben, POSITION_NAME=daten.POSITION_NAME,
                                 KADER_SOLL=daten.KADER_SOLL, BUDGET=daten.BUDGET,
                                 statisch=statisch, AKTION_NAME=DETAIL_NAMEN, CHIP_NAME=CHIPS,
                                 CHIP_TEXT=CHIP_TEXT)
    return app
