from flask import Blueprint, render_template

from .supabase_client import current_user, get_supabase

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    user = current_user()
    todos, error = [], None
    try:
        # Verbindungstest: liest die Testtabelle todos (öffentlich lesbar per RLS-Policy).
        todos = get_supabase().table("todos").select("id, title").order("id").execute().data
    except Exception as e:
        error = str(e)
    return render_template("index.html", user=user, todos=todos, error=error)
