# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import datetime

from cryptography.fernet import Fernet
from sqlalchemy import text

from app import crypto
from app.db import SessionLocal, engine
from app.models import Activity, Client, SafetyDetection, User


def test_phi_is_ciphertext_at_rest_and_decrypts_via_orm(migrated_db, monkeypatch):
    # Activate a real cipher for the whole test (bind + read all use it).
    monkeypatch.setattr(crypto, "_fernet", Fernet(Fernet.generate_key()))

    canary_name = "Jordan Vance CANARY"
    canary_note = "client reported CANARY panic at the grocery store"
    canary_span = "I want to CANARY end it all"

    with SessionLocal() as s:
        u = User(username="encrest-owner", password_hash="x")
        s.add(u)
        s.flush()
        c = Client(identifier="ENC-1", name=canary_name,
                   date_of_birth=datetime.date(1985, 3, 4),
                   presenting_concerns=canary_note, owner_id=u.id)
        s.add(c)
        s.commit()
        cid = c.id
        a = Activity(client_id=cid, type="session_note",
                     inputs={"raw": canary_note}, final_content=canary_note)
        s.add(a)
        s.commit()
        aid = a.id
        d = SafetyDetection(activity_id=aid, category="suicidal_ideation",
                            span_text=canary_span, detected_by="lexicon")
        s.add(d)
        s.commit()

    # Raw SQL bypasses the decorators: the STORED bytes must be ciphertext.
    with engine.connect() as conn:
        raw_name, raw_dob, raw_concerns = conn.execute(text(
            "SELECT name, date_of_birth, presenting_concerns FROM client WHERE id = :i"
        ), {"i": str(cid)}).one()
        assert canary_name not in raw_name
        assert "1985" not in raw_dob
        assert canary_note not in raw_concerns
        raw_inputs, raw_final = conn.execute(text(
            "SELECT inputs, final_content FROM activity WHERE id = :i"
        ), {"i": str(aid)}).one()
        assert canary_note not in raw_inputs      # inputs (JSON text) encrypted
        assert canary_note not in raw_final       # final_content encrypted
        (raw_span,) = conn.execute(text(
            "SELECT span_text FROM safety_detection WHERE activity_id = :i"
        ), {"i": str(aid)}).one()
        assert canary_span not in raw_span

    # Fresh ORM sessions decrypt back to plaintext (round-trip integrity).
    with SessionLocal() as s:
        gc = s.get(Client, cid)
        assert gc.name == canary_name
        assert gc.date_of_birth == datetime.date(1985, 3, 4)
        assert gc.presenting_concerns == canary_note
        ga = s.get(Activity, aid)
        assert ga.inputs == {"raw": canary_note}
        assert ga.final_content == canary_note

    # Clean up so the encrypted rows don't confuse keyless list tests in this
    # session-scoped DB (cascade removes the activity + detection).
    with SessionLocal() as s:
        s.delete(s.get(Client, cid))
        s.commit()
