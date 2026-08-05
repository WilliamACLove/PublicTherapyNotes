# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""`generate` must refuse to draft a clinical note from nothing.

With no typed capture and no approved transcript, the endpoint would ask the model to write a
session note from an empty source — the model would invent one entirely. That is the exact defect
the whole product is built against ("the LLM only structures verified truth, never extrapolates").

Unreachable through the UI today, because `CaptureForm` returns early and `NoteView` has no
regenerate control. The 2026-08-01 draft-scoped delete makes an empty source an ordinary state, so
the guard belongs on the server — the same posture the cloud pin takes, where the picker hides the
option and the server refuses it regardless.
"""
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, SessionRecording, TranscriptSegment


def _draft(c, *, text):
    cid = c.post("/v1/clients", json={"identifier": f"GES-{uuid.uuid4().hex[:6]}"}).json()["id"]
    return c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]


def test_no_capture_and_no_transcript_is_refused(migrated_db):
    c = make_authed_client(migrated_db)
    aid = _draft(c, text="")

    r = c.post(f"/v1/activities/{aid}/generate")
    assert r.status_code == 409
    assert r.json()["detail"] == "nothing to draft from — this note has no source material"


def test_a_whitespace_only_capture_is_refused(migrated_db):
    """'   ' is no more draftable than ''."""
    c = make_authed_client(migrated_db)
    r = c.post(f"/v1/activities/{_draft(c, text='   ')}/generate")
    assert r.status_code == 409


def test_a_typed_capture_still_generates(migrated_db):
    c = make_authed_client(migrated_db)
    aid = _draft(c, text="she described the argument with her sister")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            side_effect=lambda request: _env("Note body.")
        )
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft == "Note body."


def test_a_transcript_alone_still_generates(migrated_db):
    """The recorded-session case: no typed capture is normal and correct there. Refusing it
    would break every recorded session for a rule about empty notes."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, text="")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.transcript_derived = True
        rec = SessionRecording(activity_id=a.id, mime_type="audio/webm", status="approved")
        s.add(rec)
        s.flush()
        s.add(TranscriptSegment(recording_id=rec.id, seq=0, start_ms=0, end_ms=4000,
                                text="the client described the week"))
        s.add(a)
        s.commit()

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            side_effect=lambda request: _env("Note body.")
        )
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft == "Note body."
