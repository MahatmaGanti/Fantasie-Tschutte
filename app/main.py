from flask import Blueprint, render_template

from . import daten
from .supabase_client import current_user

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    user = current_user()
    team = daten.eigenes_team(user.id) if user else None
    return render_template("index.html", user=user, team=team, runde=daten.naechste_runde())
