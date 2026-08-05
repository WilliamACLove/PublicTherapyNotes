# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pytest

from app import auth, manage
from app.db import SessionLocal
from app.models import User


def test_create_user_persists_hashed_password(migrated_db):
    manage.create_user("dave", "s3cret", display_name="Dave")
    with SessionLocal() as db:
        u = db.query(User).filter_by(username="dave").one()
        assert u.display_name == "Dave"
        assert u.password_hash != "s3cret"
        assert auth.verify_password("s3cret", u.password_hash) is True


def test_create_user_rejects_duplicate(migrated_db):
    manage.create_user("erin", "pw")
    with pytest.raises(ValueError):
        manage.create_user("erin", "pw2")


def test_set_password_rehashes(migrated_db):
    manage.create_user("frank", "old")
    manage.set_password("frank", "new")
    with SessionLocal() as db:
        u = db.query(User).filter_by(username="frank").one()
        assert auth.verify_password("new", u.password_hash) is True
        assert auth.verify_password("old", u.password_hash) is False


def test_deactivate_user(migrated_db):
    manage.create_user("gina", "pw")
    manage.deactivate_user("gina")
    with SessionLocal() as db:
        assert db.query(User).filter_by(username="gina").one().is_active is False
