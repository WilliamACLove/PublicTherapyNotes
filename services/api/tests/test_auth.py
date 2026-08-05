# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from app import auth
from app.db import SessionLocal
from app.models import AuthSession, User


def _make_request(cookies: dict):
    # Minimal object with a .cookies attribute (what current_user reads).
    class _Req:
        def __init__(self, c):
            self.cookies = c
    return _Req(cookies)


def test_password_hash_round_trip():
    h = auth.hash_password("s3cret")
    assert h != "s3cret"
    assert auth.verify_password("s3cret", h) is True
    assert auth.verify_password("wrong", h) is False


def test_create_session_stores_only_the_hash(migrated_db):
    with SessionLocal() as db:
        u = User(username="u1", password_hash=auth.hash_password("pw"))
        db.add(u)
        db.commit()
        token = auth.create_session(db, u)
    # The raw token is NOT in the DB; only its sha256 hash is.
    want_hash = hashlib.sha256(token.encode()).hexdigest()
    with SessionLocal() as db:
        # migrated_db is session-scoped and auth is now exercised across the whole
        # suite (every authed-client test mints a session), so other tests leave rows
        # behind — scope the lookup to the token just minted rather than assume the
        # table holds exactly one row (same pattern as test_current_user_401_on_expired_session below).
        row = db.query(AuthSession).filter_by(token_hash=want_hash).one()
        assert row.token_hash == want_hash
        assert token not in {r.token_hash for r in db.query(AuthSession).all()}


def test_current_user_resolves_valid_cookie(migrated_db):
    with SessionLocal() as db:
        u = User(username="u2", password_hash=auth.hash_password("pw"))
        db.add(u)
        db.commit()
        token = auth.create_session(db, u)
        uid = u.id
    with SessionLocal() as db:
        got = auth.current_user(_make_request({auth.COOKIE_NAME: token}), db)
        assert got.id == uid


@pytest.mark.parametrize("cookies", [{}, {"tn_session": "not-a-real-token"}])
def test_current_user_401_without_valid_session(migrated_db, cookies):
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as ei:
            auth.current_user(_make_request(cookies), db)
        assert ei.value.status_code == 401


def test_current_user_401_on_expired_session(migrated_db):
    with SessionLocal() as db:
        u = User(username="u3", password_hash=auth.hash_password("pw"))
        db.add(u)
        db.commit()
        token = auth.create_session(db, u)
        # Force expiry into the past. (migrated_db is session-scoped, so earlier tests
        # in this file leave rows behind — scope the lookup to the token just minted
        # rather than assume the table holds exactly one row.)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = db.query(AuthSession).filter_by(token_hash=token_hash).one()
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as ei:
            auth.current_user(_make_request({auth.COOKIE_NAME: token}), db)
        assert ei.value.status_code == 401


def test_revoke_session_then_401(migrated_db):
    with SessionLocal() as db:
        u = User(username="u4", password_hash=auth.hash_password("pw"))
        db.add(u)
        db.commit()
        token = auth.create_session(db, u)
    with SessionLocal() as db:
        auth.revoke_session(db, token)
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as ei:
            auth.current_user(_make_request({auth.COOKIE_NAME: token}), db)
        assert ei.value.status_code == 401


def test_current_user_401_for_inactive_user(migrated_db):
    with SessionLocal() as db:
        u = User(username="u5", password_hash=auth.hash_password("pw"), is_active=False)
        db.add(u)
        db.commit()
        token = auth.create_session(db, u)
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as ei:
            auth.current_user(_make_request({auth.COOKIE_NAME: token}), db)
        assert ei.value.status_code == 401
