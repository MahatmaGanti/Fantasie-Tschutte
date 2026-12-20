"""Einem Konto die Admin-Rolle geben oder wegnehmen (BEN-07).

Die Rolle steht in app_metadata und kann nur mit dem Secret Key gesetzt werden,
nie vom Manager selbst. Wirkt nach dem nächsten Login.

    python -m jobs.admin_rolle du@beispiel.ch            Admin machen
    python -m jobs.admin_rolle du@beispiel.ch --entfernen
"""

import argparse
import os
import sys

from dotenv import load_dotenv
from supabase import create_client


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("email")
    ap.add_argument("--entfernen", action="store_true")
    args = ap.parse_args(argv)
    load_dotenv()
    db = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SECRET_KEY"])
    seite = 1
    while True:
        users = db.auth.admin.list_users(page=seite, per_page=200)
        if not users:
            print("Kein Konto mit dieser E-Mail gefunden.", file=sys.stderr)
            return 1
        u = next((u for u in users if (u.email or "").lower() == args.email.lower()), None)
        if u:
            break
        seite += 1
    meta = dict(u.app_metadata or {})
    if args.entfernen:
        meta.pop("rolle", None)
    else:
        meta["rolle"] = "admin"
    db.auth.admin.update_user_by_id(u.id, {"app_metadata": meta})
    print(f"{args.email}: {'Manager' if args.entfernen else 'Admin'}. Bitte neu einloggen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
