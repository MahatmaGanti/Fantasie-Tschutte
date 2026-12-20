import os

from dotenv import load_dotenv
from flask import Flask

WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ["FLASK_SECRET_KEY"]
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    from . import daten
    from .auth import bp as auth_bp
    from .main import bp as main_bp
    from .spielplan import bp as spielplan_bp
    from .spieler import bp as spieler_bp
    from .team import bp as team_bp
    from .transfers import bp as transfers_bp

    for bp in (auth_bp, main_bp, spieler_bp, team_bp, transfers_bp, spielplan_bp):
        app.register_blueprint(bp)

    @app.template_filter("zeit")
    def zeit_filter(iso, format="%d.%m. %H:%M"):
        t = daten.zeit(iso)
        if t is None:
            return "offen"
        return f"{WOCHENTAGE[t.weekday()]} {t.strftime(format)}"

    @app.template_filter("mio")
    def mio_filter(wert):
        return "–" if wert is None else f"{float(wert):.1f}"

    @app.context_processor
    def nutzer():
        from .supabase_client import current_user
        return {"user": current_user()}

    app.jinja_env.globals.update(farben=daten.farben, POSITION_NAME=daten.POSITION_NAME,
                                 KADER_SOLL=daten.KADER_SOLL, BUDGET=daten.BUDGET)
    return app
