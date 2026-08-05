# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""User-provisioning CLI (multi-user LAN sub-project A). Run inside the api container:
`docker compose exec api python -m app.manage create-user --username alice`.
No HTTP self-registration surface exists — this writes to the DB directly."""

import argparse
import getpass
import sys

from sqlalchemy import select

from app.auth import hash_password
from app.db import SessionLocal
from app.models import User


def create_user(username: str, password: str, display_name: str = "") -> None:
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.username == username)) is not None:
            raise ValueError(f"user already exists: {username}")
        db.add(User(username=username, password_hash=hash_password(password), display_name=display_name))
        db.commit()


def set_password(username: str, password: str) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            raise ValueError(f"no such user: {username}")
        user.password_hash = hash_password(password)
        db.commit()


def deactivate_user(username: str) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            raise ValueError(f"no such user: {username}")
        user.is_active = False
        db.commit()


def list_users() -> list[tuple[str, str, bool]]:
    with SessionLocal() as db:
        return [(u.username, u.display_name, u.is_active) for u in db.scalars(select(User))]


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.manage", description="TherapyNotes user provisioning")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_create = sub.add_parser("create-user")
    p_create.add_argument("--username", required=True)
    p_create.add_argument("--display-name", default="")
    p_set = sub.add_parser("set-password")
    p_set.add_argument("--username", required=True)
    p_deact = sub.add_parser("deactivate-user")
    p_deact.add_argument("--username", required=True)
    sub.add_parser("list-users")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "create-user":
            create_user(args.username, getpass.getpass("Password: "), args.display_name)
            print(f"created {args.username}")
        elif args.cmd == "set-password":
            set_password(args.username, getpass.getpass("New password: "))
            print(f"password updated for {args.username}")
        elif args.cmd == "deactivate-user":
            deactivate_user(args.username)
            print(f"deactivated {args.username}")
        elif args.cmd == "list-users":
            for name, display, active in list_users():
                print(f"{name}\t{display}\t{'active' if active else 'inactive'}")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
