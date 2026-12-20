"""Registrieren, An- und Abmelden, Passwort zurücksetzen (BEN-01 bis BEN-04)."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from supabase_auth.errors import AuthError

from .supabase_client import current_user, get_supabase

bp = Blueprint("auth", __name__, url_prefix="/auth")

# Supabase-Fehlercodes in verständliche Meldungen. Bei falschen Zugangsdaten verrät
# die Meldung nicht, ob es die E-Mail gibt (FSL-25).
MELDUNGEN = {
    "invalid_credentials": "E-Mail oder Passwort stimmen nicht.",
    "email_not_confirmed": "Bitte bestätige zuerst deine E-Mail über den Link im Postfach.",
    "user_already_exists": "Mit dieser E-Mail gibt es schon ein Konto. Melde dich an oder setze dein Passwort zurück.",
    "email_exists": "Mit dieser E-Mail gibt es schon ein Konto. Melde dich an oder setze dein Passwort zurück.",
    "weak_password": "Das Passwort ist zu schwach. Nimm mindestens 8 Zeichen mit Buchstaben und Zahlen.",
    "same_password": "Das neue Passwort muss sich vom alten unterscheiden.",
    "over_email_send_rate_limit": "Es wurden gerade zu viele E-Mails verschickt. Versuch es in ein paar Minuten nochmals.",
    "over_request_rate_limit": "Zu viele Versuche. Warte kurz und versuch es nochmals.",
}


def meldung(e: AuthError, standard: str) -> str:
    return MELDUNGEN.get(getattr(e, "code", None) or "", standard)


def sicheres_ziel(ziel: str | None) -> str:
    """Nur Pfade innerhalb der App, keine fremden Adressen."""
    ziel = ziel or ""
    return ziel if ziel.startswith("/") and not ziel.startswith("//") else url_for("main.index")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            get_supabase().auth.sign_in_with_password(
                {"email": request.form["email"], "password": request.form["password"]}
            )
        except AuthError as e:
            flash(meldung(e, "E-Mail oder Passwort stimmen nicht."), "error")
            return render_template("login.html", mode="login"), 400
        return redirect(sicheres_ziel(request.args.get("next")))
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
            flash(meldung(e, "Die Registrierung hat nicht geklappt. Bitte versuch es nochmals."), "error")
            return render_template("login.html", mode="signup"), 400
        # Bei eingeschalteter Bestätigung meldet Supabase eine schon registrierte E-Mail
        # nicht als Fehler, sondern mit einem Nutzer ohne Identitäten.
        if res.user is not None and res.user.identities == []:
            flash(MELDUNGEN["user_already_exists"], "error")
            return render_template("login.html", mode="signup"), 400
        if res.session is None:
            flash("Fast geschafft: Bitte bestätige deine E-Mail über den Link im Postfach.", "info")
            return redirect(url_for("auth.login"))
        return redirect(url_for("main.index"))
    return render_template("login.html", mode="signup")


@bp.route("/callback")
def callback():
    """Ziel der Links aus den E-Mails (Bestätigung und Passwort-Reset, PKCE-Flow)."""
    code = request.args.get("code")
    if code:
        try:
            get_supabase().auth.exchange_code_for_session({"auth_code": code})
        except AuthError:
            flash("Der Link ist abgelaufen oder wurde schon benutzt. Bitte fordere einen neuen an.", "error")
            return redirect(url_for("auth.login"))
    return redirect(sicheres_ziel(session.pop("nach_callback", None)))


@bp.route("/passwort-vergessen", methods=["GET", "POST"])
def passwort_vergessen():
    if request.method == "POST":
        session["nach_callback"] = url_for("auth.passwort_neu")
        try:
            get_supabase().auth.reset_password_for_email(
                request.form["email"], {"redirect_to": url_for("auth.callback", _external=True)}
            )
        except AuthError as e:
            if getattr(e, "code", None) in ("over_email_send_rate_limit", "over_request_rate_limit"):
                flash(meldung(e, ""), "error")
                return render_template("passwort.html", mode="vergessen"), 429
        # Gleiche Meldung, ob es die E-Mail gibt oder nicht
        flash("Falls es zu dieser E-Mail ein Konto gibt, ist ein Link zum Zurücksetzen unterwegs. "
              "Öffne ihn im selben Browser.", "info")
        return redirect(url_for("auth.login"))
    return render_template("passwort.html", mode="vergessen")


@bp.route("/passwort-neu", methods=["GET", "POST"])
def passwort_neu():
    if current_user() is None:
        flash("Der Link ist abgelaufen. Bitte fordere einen neuen an.", "error")
        return redirect(url_for("auth.passwort_vergessen"))
    if request.method == "POST":
        if request.form["password"] != request.form.get("password2"):
            flash("Die beiden Passwörter sind nicht gleich.", "error")
            return render_template("passwort.html", mode="neu"), 400
        try:
            get_supabase().auth.update_user({"password": request.form["password"]})
        except AuthError as e:
            flash(meldung(e, "Das Passwort konnte nicht gespeichert werden."), "error")
            return render_template("passwort.html", mode="neu"), 400
        flash("Dein neues Passwort ist gespeichert.", "info")
        return redirect(url_for("main.index"))
    return render_template("passwort.html", mode="neu")


@bp.post("/logout")
def logout():
    get_supabase().auth.sign_out()
    session.clear()
    return redirect(url_for("main.index"))
