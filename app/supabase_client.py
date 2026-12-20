"""Supabase-Client pro Request.

Die Auth-Session (Access- und Refresh-Token) liegt im signierten Flask-Session-Cookie.
So kennt jeder Request den eingeloggten Nutzer, und Row Level Security in der
Datenbank greift mit seinen Rechten. Es wird nur der Publishable Key verwendet.
"""

import os

from flask import g, session
from supabase import Client, ClientOptions, create_client
from supabase_auth import SyncSupportedStorage


class FlaskSessionStorage(SyncSupportedStorage):
    def get_item(self, key: str) -> str | None:
        return session.get(key)

    def set_item(self, key: str, value: str) -> None:
        session[key] = value

    def remove_item(self, key: str) -> None:
        session.pop(key, None)


def get_supabase() -> Client:
    if "supabase" not in g:
        g.supabase = create_client(
            os.environ["SUPABASE_URL"],
            os.environ["SUPABASE_PUBLISHABLE_KEY"],
            options=ClientOptions(storage=FlaskSessionStorage(), flow_type="pkce"),
        )
    return g.supabase


def current_user():
    """Eingeloggter Nutzer oder None (einmal pro Request abgefragt)."""
    if "user" not in g:
        try:
            res = get_supabase().auth.get_user()
        except Exception:
            res = None
        g.user = res.user if res else None
    return g.user
