# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
from app.models import Activity


def test_activity_has_model_audit_column():
    assert "model_audit" in Activity.__table__.columns
    assert Activity.__table__.columns["model_audit"].nullable is True


def test_sign_nulls_model_audit(client, auth_headers, a_draft_with_audit):
    # a_draft_with_audit: a signed-in user's draft activity with model_audit set (fixture).
    r = client.post(f"/v1/activities/{a_draft_with_audit}/sign", headers=auth_headers)
    assert r.status_code == 200
    import uuid

    from app.db import SessionLocal
    from app.models import Activity
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(a_draft_with_audit)).model_audit is None
