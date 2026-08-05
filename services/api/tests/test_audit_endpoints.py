# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid


def test_audit_available_then_cleared_on_sign(client, auth_headers, a_draft_with_audit):
    r = client.get(f"/v1/activities/{a_draft_with_audit}/audit", headers=auth_headers)
    assert r.status_code == 200 and r.json()["status"] == "available"
    assert r.json()["calls"][0]["label"] == "synthesis"
    client.post(f"/v1/activities/{a_draft_with_audit}/sign", headers=auth_headers)
    r2 = client.get(f"/v1/activities/{a_draft_with_audit}/audit", headers=auth_headers)
    assert r2.json() == {"status": "cleared", "calls": []}


def test_audit_on_an_unsigned_draft_with_no_stored_audit_is_unavailable_not_cleared(
    client, auth_headers, a_plain_draft
):
    """Fix wave, Important 1 (2026-08-02): a draft that has never been signed must never be told
    its audit "was cleared when this note was signed" — that names an event (a sign) that hasn't
    happened. `a_plain_draft` has no `model_audit` and was never signed; the server must say
    'unavailable', which the UI renders as a no-event line, not 'cleared'."""
    r = client.get(f"/v1/activities/{a_plain_draft}/audit", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"status": "unavailable", "calls": []}


def test_delete_draft_removes_it(client, auth_headers, a_plain_draft):
    r = client.delete(f"/v1/activities/{a_plain_draft}", headers=auth_headers)
    assert r.status_code == 204
    assert client.get(f"/v1/activities/{a_plain_draft}", headers=auth_headers).status_code == 404


def test_delete_signed_is_conflict(client, auth_headers, a_signed_activity):
    assert client.delete(f"/v1/activities/{a_signed_activity}", headers=auth_headers).status_code == 409


def test_delete_other_users_draft_is_404(client, auth_headers, other_users_draft):
    assert client.delete(f"/v1/activities/{other_users_draft}", headers=auth_headers).status_code == 404


def test_delete_draft_cascades_to_verification_and_safety_rows(client, auth_headers, a_draft_with_children):
    from app.db import SessionLocal
    from app.models import QuotationVerification, SafetyDetection

    aid = uuid.UUID(a_draft_with_children)
    with SessionLocal() as s:
        assert s.query(QuotationVerification).filter_by(activity_id=aid).count() == 1
        assert s.query(SafetyDetection).filter_by(activity_id=aid).count() == 1

    r = client.delete(f"/v1/activities/{a_draft_with_children}", headers=auth_headers)
    assert r.status_code == 204

    with SessionLocal() as s:
        assert s.query(QuotationVerification).filter_by(activity_id=aid).count() == 0
        assert s.query(SafetyDetection).filter_by(activity_id=aid).count() == 0
