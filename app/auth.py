from flask import Blueprint, flash, redirect, render_template, request, url_for
from supabase_auth.errors import AuthError

from .supabase_client import get_supabase

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            get_supabase().auth.sign_in_with_password(
                {"email": request.form["email"], "password": request.form["password"]}
            )
        except AuthError as e:
            flash(f"Login fehlgeschlagen: {e.message}", "error")
            return render_template("login.html", mode="login"), 400
        ziel = request.args.get("next") or ""
        # Nur Pfade innerhalb der App, keine fremden Adressen
        return redirect(ziel if ziel.startswith("/") and not ziel.startswith("//") else url_for("main.index"))
    return render_template("login.html", mode="login")


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        try:
            res = get_supabase().auth.sign_up(
                {
                    "email": request.form["email"],
                    "password": request.form["password"],
                    "options": {"email_redirect_to": url_for("auth.callback", _external=True)},
                }
            )
        except AuthError as e:
            flash(f"Registrierung fehlgeschlagen: {e.message}", "error")
            return render_template("login.html", mode="signup"), 400
        if res.session is None:
            flash("Fast geschafft: Bitte bestätige deine E-Mail über den Link im Postfach.", "info")
            return redirect(url_for("auth.login"))
        return redirect(url_for("main.index"))
    return render_template("login.html", mode="signup")


@bp.route("/callback")
def callback():
    """Ziel des Bestätigungslinks aus der E-Mail (PKCE-Flow)."""
    code = request.args.get("code")
    if code:
        try:
            get_supabase().auth.exchange_code_for_session({"auth_code": code})
        except AuthError as e:
            flash(f"Bestätigung fehlgeschlagen: {e.message}", "error")
            return redirect(url_for("auth.login"))
    return redirect(url_for("main.index"))


@bp.post("/logout")
def logout():
    get_supabase().auth.sign_out()
    return redirect(url_for("main.index"))
