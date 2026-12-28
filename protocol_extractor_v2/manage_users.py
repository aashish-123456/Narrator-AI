"""Local recovery for Narrator AI sign-in (no web access needed).

    python manage_users.py create-admin --username admin.user --name "Admin User"
    python manage_users.py reset-admin admin.user     # new temporary password, signs them out
    python manage_users.py list

Uses the same database as the app (pip_bridge). Temporary passwords are printed once.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# MUST come before anything imports pip_api: pip_bridge points DATABASE_URL at the app database
# (pip-platform/var-v2/pip.db). Imported later, pip_api would already be bound to its own default.
import pip_bridge  # noqa: E402


def _db():
    from pip_api.db.base import session_scope
    pip_bridge._ensure_db()
    pip_bridge.bootstrap_org()
    return session_scope()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Narrator AI account recovery")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin", help="create an administrator account")
    c.add_argument("--username", required=True)
    c.add_argument("--name", required=True)
    r = sub.add_parser("reset-admin", help="give an account a new temporary password")
    r.add_argument("username")
    sub.add_parser("list", help="list accounts")
    args = ap.parse_args(argv)

    from narrator_auth import accounts
    from narrator_auth.models import AppAccount
    from pip_api.db.models import Role
    with _db() as db:
        if args.cmd == "create-admin":
            temp = accounts.generate_temp_password()
            try:
                acc = accounts.create_account(db, full_name=args.name, username=args.username, password=temp,
                                              role=Role.ADMIN, must_change=True)
            except ValueError as e:
                print(f"Couldn't create the account: {e}", file=sys.stderr)
                return 1
            print(f"Created administrator {acc.username}\nTemporary password: {temp}\n"
                  "They'll choose a new password at first sign-in.")
            return 0
        if args.cmd == "reset-admin":
            try:
                uname = accounts.normalize_username(args.username)
            except ValueError:
                uname = ""
            acc = db.query(AppAccount).filter(AppAccount.username == uname).one_or_none() if uname else None
            if acc is None:
                print(f"No account named {args.username}. Run 'list' to see accounts.", file=sys.stderr)
                return 1
            temp = accounts.reset_password(db, acc.user_id, actor_id=None)
            print(f"Reset {acc.username}\nTemporary password: {temp}\nAll of their sessions were signed out.")
            return 0
        for p in accounts.list_accounts(db):
            role = "Administrator" if p["is_admin"] else "User"
            print(f"{p['username']:<24} {role:<14} {p['status']:<13} {p['full_name']}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
