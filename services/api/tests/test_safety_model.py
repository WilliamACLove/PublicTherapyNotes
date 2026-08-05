# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.


def test_safety_detection_row_roundtrips(migrated_db):
    from app.db import SessionLocal
    from app.models import Activity, Client, SafetyDetection, User

    with SessionLocal() as s:
        u = User(username="smodel-owner", password_hash="x")
        s.add(u)
        s.flush()
        c = Client(identifier="C-safety", owner_id=u.id)
        s.add(c)
        s.flush()
        a = Activity(client_id=c.id, type="session_note", status="draft", format="PIRP")
        s.add(a)
        s.flush()
        s.add(SafetyDetection(
            activity_id=a.id, category="suicidal_ideation",
            span_text="I don't want to be here anymore.", detected_by="lexicon", in_note=False,
        ))
        s.commit()
        rows = s.query(SafetyDetection).filter_by(activity_id=a.id).all()
        assert len(rows) == 1
        assert rows[0].category == "suicidal_ideation"
        assert rows[0].acknowledged is False
        assert rows[0].acknowledged_at is None
