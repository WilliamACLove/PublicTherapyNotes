# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from fastapi.testclient import TestClient

from app.main import app


def test_status_requires_auth(migrated_db):
    # No session cookie -> the include-level current_user dependency 401s.
    r = TestClient(app).get("/v1/status")
    assert r.status_code == 401


def test_status_reports_live_phi_encryption(client, monkeypatch):
    from app import crypto

    # Encryption ON (a cipher is configured) -> True. `object()` stands in for a
    # Fernet; the status path only checks `is not None`, never encrypts.
    monkeypatch.setattr(crypto, "_fernet", object())
    assert client.get("/v1/status").json() == {"phi_encryption_at_rest": True}

    # Encryption OFF (opt-in, no key) -> False.
    monkeypatch.setattr(crypto, "_fernet", None)
    assert client.get("/v1/status").json() == {"phi_encryption_at_rest": False}
