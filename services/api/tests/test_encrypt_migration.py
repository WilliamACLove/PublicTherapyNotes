# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import datetime

from app.db import SessionLocal
from app.models import Activity, Client, TreatmentGoal, User


def test_phi_columns_are_encrypted_types(migrated_db):
    assert type(Client.__table__.c.name.type).__name__ == "EncryptedString"
    assert type(Client.__table__.c.date_of_birth.type).__name__ == "EncryptedDate"
    assert type(Activity.__table__.c.inputs.type).__name__ == "EncryptedJSON"
    assert type(Activity.__table__.c.final_content.type).__name__ == "EncryptedString"
    # Non-PHI stays plain (regression guard).
    assert type(Activity.__table__.c.status.type).__name__ == "String"


def test_server_default_dropped_on_encrypted_text(migrated_db):
    # A DB-level '' is plaintext and would fail-loud on a keyed read; it must be gone.
    assert Client.__table__.c.presenting_concerns.server_default is None
    assert TreatmentGoal.__table__.c.description.server_default is None


def test_keyless_round_trip_through_orm(migrated_db):
    # Default test process is keyless => plaintext passthrough; the ORM round-trips.
    with SessionLocal() as s:
        u = User(username="encmig-owner", password_hash="x")
        s.add(u)
        s.flush()
        c = Client(identifier="MIG-1", name="Alice",
                   date_of_birth=datetime.date(1990, 1, 2),
                   presenting_concerns="anxiety", owner_id=u.id)
        s.add(c)
        s.commit()
        cid = c.id
    with SessionLocal() as s:
        got = s.get(Client, cid)
        assert got.name == "Alice"
        assert got.date_of_birth == datetime.date(1990, 1, 2)
        assert got.presenting_concerns == "anxiety"
        a = Activity(client_id=cid, type="session_note",
                     inputs={"text": "hi"}, final_content="note body")
        s.add(a)
        s.commit()
        aid = a.id
    with SessionLocal() as s:
        ga = s.get(Activity, aid)
        assert ga.inputs == {"text": "hi"}
        assert ga.final_content == "note body"
