# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.db import SessionLocal
from app.models import AuthSession, User


def test_user_and_session_tables_exist(migrated_db):
    assert User.__tablename__ == "app_user"
    assert AuthSession.__tablename__ == "auth_session"
    ucols = {c.name for c in User.__table__.columns}
    assert ucols == {"id", "username", "password_hash", "display_name", "is_active", "retain_therapist_source", "retain_transcript", "created_at"}
    scols = {c.name for c in AuthSession.__table__.columns}
    assert scols == {"id", "user_id", "token_hash", "created_at", "expires_at"}
    assert User.__table__.c.username.unique is True
    assert AuthSession.__table__.c.token_hash.unique is True


def test_user_row_round_trips(migrated_db):
    with SessionLocal() as s:
        u = User(username="alice", password_hash="x", display_name="Alice")
        s.add(u)
        s.commit()
        uid = u.id
    with SessionLocal() as s:
        got = s.get(User, uid)
        assert got.username == "alice"
        assert got.is_active is True        # server_default true
