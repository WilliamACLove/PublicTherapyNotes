# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The retention preference API: workspace defaults + per-client override.

Owner-scoping is not optional here — a retention preference governs destruction of PHI, so a
cross-user write would be a data-loss primitive.
"""
import uuid

from authhelper import make_authed_client


def _a_client(c):
    return c.post("/v1/clients", json={"identifier": f"API-{uuid.uuid4().hex[:6]}"}).json()["id"]


def test_defaults_match_the_shipped_posture(migrated_db):
    c = make_authed_client(migrated_db)
    got = c.get("/v1/retention").json()
    assert got == {"retain_therapist_source": True, "retain_transcript": False}


def test_updating_one_default_leaves_the_other_alone(migrated_db):
    c = make_authed_client(migrated_db)
    got = c.put("/v1/retention", json={"retain_transcript": True}).json()
    assert got == {"retain_therapist_source": True, "retain_transcript": True}
    assert c.get("/v1/retention").json() == got


def test_defaults_are_per_user_not_global(migrated_db):
    alice = make_authed_client(migrated_db)
    bob = make_authed_client(migrated_db)
    alice.put("/v1/retention", json={"retain_therapist_source": False})
    assert bob.get("/v1/retention").json()["retain_therapist_source"] is True


def test_retention_endpoints_require_auth(migrated_db):
    from fastapi.testclient import TestClient

    from app.main import app

    anon = TestClient(app)
    assert anon.get("/v1/retention").status_code == 401
    assert anon.put("/v1/retention", json={"retain_transcript": True}).status_code == 401


def test_client_override_round_trips(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _a_client(c)
    assert c.get(f"/v1/clients/{cid}").json()["retain_therapist_source"] is None  # inherit
    got = c.put(f"/v1/clients/{cid}/retention", json={"retain_therapist_source": False}).json()
    assert got["retain_therapist_source"] is False
    assert got["retain_transcript"] is None  # untouched, still inheriting
    assert c.get(f"/v1/clients/{cid}").json()["retain_therapist_source"] is False


def test_client_override_can_be_reset_to_inherit(migrated_db):
    """An explicit null means 'inherit', which is distinct from omitting the field."""
    c = make_authed_client(migrated_db)
    cid = _a_client(c)
    c.put(f"/v1/clients/{cid}/retention", json={"retain_therapist_source": False})
    got = c.put(f"/v1/clients/{cid}/retention", json={"retain_therapist_source": None}).json()
    assert got["retain_therapist_source"] is None


def test_omitting_a_field_leaves_it_unchanged(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _a_client(c)
    c.put(f"/v1/clients/{cid}/retention", json={"retain_transcript": True})
    got = c.put(f"/v1/clients/{cid}/retention", json={"retain_therapist_source": False}).json()
    assert got["retain_transcript"] is True


def test_cross_user_client_override_is_404(migrated_db):
    alice = make_authed_client(migrated_db)
    bob = make_authed_client(migrated_db)
    cid = _a_client(alice)
    r = bob.put(f"/v1/clients/{cid}/retention", json={"retain_therapist_source": False})
    assert r.status_code == 404
    assert alice.get(f"/v1/clients/{cid}").json()["retain_therapist_source"] is None
