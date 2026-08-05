# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Slice-D app-surface hardening: the legacy raw-prompt route is gone, the FastAPI
schema/docs routes are closed, and the session cookie is Secure when configured."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_v1_generate_is_retired():
    # The legacy unscoped raw-prompt proxy is removed (nothing used it).
    assert client.post("/v1/generate", json={"prompt": "hi"}).status_code == 404


def test_docs_routes_are_closed():
    for path in ("/openapi.json", "/docs", "/redoc"):
        assert client.get(path).status_code == 404, path


def test_login_cookie_is_secure_when_configured(migrated_db, monkeypatch):
    # With session_cookie_secure True (the prod setting), the login Set-Cookie is Secure.
    import uuid

    from app import auth
    from app.db import SessionLocal
    from app.models import User

    monkeypatch.setattr(auth.settings, "session_cookie_secure", True)
    uname = f"secure-{uuid.uuid4().hex[:12]}"
    with SessionLocal() as db:
        db.add(User(username=uname, password_hash=auth.hash_password("pw")))
        db.commit()

    r = TestClient(app).post("/v1/auth/login", json={"username": uname, "password": "pw"})
    assert r.status_code == 200
    set_cookie = r.headers.get("set-cookie", "")
    assert "Secure" in set_cookie and "HttpOnly" in set_cookie and "SameSite=strict" in set_cookie
