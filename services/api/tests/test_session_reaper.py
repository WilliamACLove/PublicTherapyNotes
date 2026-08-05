# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Slice-D expired-session reaper: deletes only expired auth_session rows; live ones stay."""

import uuid
from datetime import UTC, datetime, timedelta

from app.auth import hash_password
from app.db import SessionLocal
from app.models import AuthSession, User
from app.session_reaper import reap_expired_sessions


def _user(db) -> User:
    u = User(username=f"reap-{uuid.uuid4().hex[:12]}", password_hash=hash_password("pw"))
    db.add(u)
    db.commit()
    return u


def test_reaper_deletes_only_expired(migrated_db):
    now = datetime.now(UTC)
    with SessionLocal() as db:
        u = _user(db)
        expired = AuthSession(user_id=u.id, token_hash=f"exp-{uuid.uuid4().hex}",
                              expires_at=now - timedelta(hours=1))
        live = AuthSession(user_id=u.id, token_hash=f"live-{uuid.uuid4().hex}",
                           expires_at=now + timedelta(hours=1))
        db.add_all([expired, live])
        db.commit()
        exp_hash, live_hash = expired.token_hash, live.token_hash

    with SessionLocal() as db:
        deleted = reap_expired_sessions(db)
        assert deleted >= 1

    with SessionLocal() as db:
        from sqlalchemy import select
        remaining = set(db.scalars(select(AuthSession.token_hash)).all())
        assert live_hash in remaining
        assert exp_hash not in remaining
