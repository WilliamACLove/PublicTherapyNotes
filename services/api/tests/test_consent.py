# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2b-1 consent workflow (FR-CAP-7): therapist attestation, standing until revoked,
owner-scoped, and honest about what it is (method + template version, not a signature)."""
import uuid

from authhelper import make_authed_client
from fastapi.testclient import TestClient

from app.main import app


def _client_id(c: TestClient) -> str:
    r = c.post("/v1/clients", json={"identifier": f"CONS-{uuid.uuid4().hex[:6]}"})
    assert r.status_code == 201
    return r.json()["id"]


def test_consent_starts_inactive(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    r = c.get(f"/v1/clients/{cid}/consent")
    assert r.status_code == 200
    assert r.json()["active"] is False


def test_attest_then_active_with_metadata(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    r = c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    assert r.status_code == 201
    body = r.json()
    assert body["active"] is True
    assert body["method"] == "verbal"
    assert body["template_version"]
    assert body["attested_at"]
    # and GET agrees
    assert c.get(f"/v1/clients/{cid}/consent").json()["active"] is True


def test_invalid_method_422(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    assert c.post(f"/v1/clients/{cid}/consent", json={"method": "telepathy"}).status_code == 422


def test_revoke_then_inactive_then_reattest(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    c.post(f"/v1/clients/{cid}/consent", json={"method": "written_on_file"})
    r = c.post(f"/v1/clients/{cid}/consent/revoke")
    assert r.status_code == 200
    assert r.json()["active"] is False
    assert c.get(f"/v1/clients/{cid}/consent").json()["active"] is False
    # re-attestation works after revocation (spec §2)
    assert c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"}).status_code == 201
    assert c.get(f"/v1/clients/{cid}/consent").json()["active"] is True


def test_consent_cross_user_404(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    cid = _client_id(a)
    assert b.get(f"/v1/clients/{cid}/consent").status_code == 404
    assert b.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"}).status_code == 404
    assert b.post(f"/v1/clients/{cid}/consent/revoke").status_code == 404


def test_consent_requires_auth(migrated_db):
    c = TestClient(app)
    fake = uuid.uuid4()
    assert c.get(f"/v1/clients/{fake}/consent").status_code == 401
    assert c.post(f"/v1/clients/{fake}/consent", json={"method": "verbal"}).status_code == 401
