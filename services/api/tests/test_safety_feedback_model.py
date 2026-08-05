# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.db import SessionLocal
from app.models import SafetyFeedback


def test_safety_feedback_table_exists_and_is_queryable(migrated_db):
    # Proves migration 0003 applied (migrated_db runs `alembic upgrade head`) and the
    # model maps to the table. A fuller round-trip is exercised by the endpoint tests.
    # NOTE: `migrated_db` is session-scoped, so this doesn't assert emptiness — other
    # tests in the same session (e.g. test_safety_feedback.py) legitimately write rows
    # before this one runs. The meaningful assertion is that the table is queryable at all.
    with SessionLocal() as s:
        assert isinstance(s.query(SafetyFeedback).all(), list)


def test_safety_feedback_columns(migrated_db):
    cols = {c.name for c in SafetyFeedback.__table__.columns}
    assert cols == {
        "id", "activity_id", "kind", "detection_id",
        "span_text", "category", "created_at", "created_by",
    }
    assert SafetyFeedback.__table__.c.detection_id.nullable is True
    assert SafetyFeedback.__table__.c.category.nullable is True
