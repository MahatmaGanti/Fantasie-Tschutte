import os

from dotenv import load_dotenv
from flask import Flask, render_template

from fantasy import zeit


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)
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
    from .konto import bp as konto_bp
    from .ranglisten import bp as ranglisten_bp
    from .main import bp as main_bp
    from .spielplan import bp as spielplan_bp
    from .spieler import bp as spieler_bp
    from .team import bp as team_bp
    from .transfers import bp as transfers_bp

    for bp in (auth_bp, main_bp, spieler_bp, team_bp, transfers_bp, spielplan_bp, ranglisten_bp,
               konto_bp, admin_bp):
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

    @app.errorhandler(403)
    def kein_zugriff(_):
        return render_template("fehler.html", titel="Kein Zugriff",
                               text="Diese Seite ist nur für Admins."), 403

    @app.template_filter("mio")
    def mio_filter(wert):
        return "–" if wert is None else f"{float(wert):.1f}"

    @app.context_processor
    def nutzer():
        from .supabase_client import current_user
        return {"user": current_user(), "ist_admin": daten.ist_admin()}

    app.jinja_env.globals.update(farben=daten.farben, POSITION_NAME=daten.POSITION_NAME,
                                 KADER_SOLL=daten.KADER_SOLL, BUDGET=daten.BUDGET)
    return app
