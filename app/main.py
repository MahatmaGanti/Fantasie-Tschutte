from flask import Blueprint, render_template

from .supabase_client import current_user

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    return render_template("index.html", user=current_user())
