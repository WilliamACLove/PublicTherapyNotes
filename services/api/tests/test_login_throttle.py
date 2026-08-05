# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Slice-D login rate-limiting: a username+IP is locked out after N failures within the
window, recovers after the lockout, is per-(username, ip), and resets on success."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.db import SessionLocal
from app.login_throttle import LoginThrottle, throttle
from app.main import app
from app.models import User


class _Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


def _throttle(clock, max_fails=3, window=100, lockout=100):
    return LoginThrottle(max_fails=max_fails, window_seconds=window,
                         lockout_seconds=lockout, clock=clock)


def test_client_ip_uses_rightmost_xff_not_client_spoofed_leftmost():
    from app.login_throttle import client_ip

    class _Req:
        def __init__(self, xff, peer="5.5.5.5"):
            self.headers = {"x-forwarded-for": xff} if xff is not None else {}
            self.client = type("C", (), {"host": peer})()

    # Caddy appends its observed real IP last; a client-spoofed left entry must be ignored.
    assert client_ip(_Req("9.9.9.9, 10.0.0.7")) == "10.0.0.7"
    assert client_ip(_Req("10.0.0.7")) == "10.0.0.7"
    assert client_ip(_Req(None)) == "5.5.5.5"   # no XFF -> socket peer


def test_locks_out_after_max_fails():
    c = _Clock()
    t = _throttle(c)
    assert not t.is_locked("alice", "1.1.1.1")
    for _ in range(3):
        assert not t.is_locked("alice", "1.1.1.1")
        t.record_failure("alice", "1.1.1.1")
    assert t.is_locked("alice", "1.1.1.1")            # 3rd failure trips the lock


def test_lockout_expires():
    c = _Clock()
    t = _throttle(c)
    for _ in range(3):
        t.record_failure("alice", "1.1.1.1")
    assert t.is_locked("alice", "1.1.1.1")
    c.advance(101)                                     # past lockout_seconds
    assert not t.is_locked("alice", "1.1.1.1")


def test_is_per_username_and_ip():
    c = _Clock()
    t = _throttle(c)
    for _ in range(3):
        t.record_failure("alice", "1.1.1.1")
    assert t.is_locked("alice", "1.1.1.1")
    assert not t.is_locked("bob", "1.1.1.1")           # different username
    assert not t.is_locked("alice", "2.2.2.2")         # different IP


def test_success_resets():
    c = _Clock()
    t = _throttle(c)
    t.record_failure("alice", "1.1.1.1")
    t.record_failure("alice", "1.1.1.1")
    t.record_success("alice", "1.1.1.1")
    for _ in range(2):
        t.record_failure("alice", "1.1.1.1")
    assert not t.is_locked("alice", "1.1.1.1")         # counter was cleared by success


def test_old_failures_fall_out_of_window():
    c = _Clock()
    t = _throttle(c)
    t.record_failure("alice", "1.1.1.1")
    c.advance(101)                                     # first failure ages out of the window
    t.record_failure("alice", "1.1.1.1")
    t.record_failure("alice", "1.1.1.1")
    assert not t.is_locked("alice", "1.1.1.1")         # only 2 in-window failures


@pytest.fixture(autouse=True)
def _reset_throttle():
    throttle.reset()
    yield
    throttle.reset()


def _make_user(username: str) -> None:
    with SessionLocal() as db:
        db.add(User(username=username, password_hash=hash_password("right-pw")))
        db.commit()


def test_login_locks_out_after_repeated_failures(migrated_db, monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings, "login_max_fails", 3)
    # The module singleton reads settings at construction; rebuild it under the patched value.
    import app.login_throttle as lt
    new_throttle = lt.LoginThrottle(max_fails=3, window_seconds=900, lockout_seconds=900)
    monkeypatch.setattr("app.login_throttle.throttle", new_throttle)
    monkeypatch.setattr("app.auth_router.throttle", new_throttle)

    uname = f"lock-{uuid.uuid4().hex[:12]}"
    _make_user(uname)
    c = TestClient(app)
    for _ in range(3):
        assert c.post("/v1/auth/login", json={"username": uname, "password": "wrong"}).status_code == 401
    # Now locked: even the CORRECT password is refused with 429 until the lockout passes.
    r = c.post("/v1/auth/login", json={"username": uname, "password": "right-pw"})
    assert r.status_code == 429


def test_successful_login_clears_failures(migrated_db):
    uname = f"ok-{uuid.uuid4().hex[:12]}"
    _make_user(uname)
    c = TestClient(app)
    c.post("/v1/auth/login", json={"username": uname, "password": "wrong"})
    c.post("/v1/auth/login", json={"username": uname, "password": "wrong"})
    assert c.post("/v1/auth/login", json={"username": uname, "password": "right-pw"}).status_code == 200
