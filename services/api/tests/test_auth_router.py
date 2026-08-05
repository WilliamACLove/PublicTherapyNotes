# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from fastapi.testclient import TestClient

from app import auth
from app.db import SessionLocal
from app.main import app
from app.models import User


def _seed_user(username="alice_router", password="pw", active=True):
    with SessionLocal() as db:
        u = User(username=username, password_hash=auth.hash_password(password), is_active=active)
        db.add(u)
        db.commit()


def test_login_sets_cookie_and_returns_user(migrated_db):
    _seed_user()
    c = TestClient(app)
    r = c.post("/v1/auth/login", json={"username": "alice_router", "password": "pw"})
    assert r.status_code == 200
    assert r.json()["username"] == "alice_router"
    assert auth.COOKIE_NAME in r.cookies


def test_login_wrong_password_is_generic_401(migrated_db):
    _seed_user(username="bob", password="right")
    c = TestClient(app)
    r = c.post("/v1/auth/login", json={"username": "bob", "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid username or password"


def test_login_unknown_user_is_same_generic_401(migrated_db):
    c = TestClient(app)
    r = c.post("/v1/auth/login", json={"username": "ghost", "password": "x"})
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid username or password"


def test_login_inactive_user_is_same_generic_401(migrated_db):
    _seed_user(username="inactive_login", password="pw", active=False)
    c = TestClient(app)
    r = c.post("/v1/auth/login", json={"username": "inactive_login", "password": "pw"})
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid username or password"


def test_me_requires_session(migrated_db):
    c = TestClient(app)
    assert c.get("/v1/auth/me").status_code == 401


def test_login_then_me_then_logout(migrated_db):
    _seed_user(username="carol", password="pw")
    c = TestClient(app)
    c.post("/v1/auth/login", json={"username": "carol", "password": "pw"})
    me = c.get("/v1/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "carol"
    assert c.post("/v1/auth/logout").status_code == 204
    # Cookie cleared + session revoked -> me now 401.
    assert c.get("/v1/auth/me").status_code == 401
