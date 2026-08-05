# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""I-2 (M2b-1 fix wave): the post-stream persist block must never resurrect
transcript-bearing state that a concurrent sign/delete/discard already purged
(same class as the 2026-07-18 mindmap purge-on-sign fix).

Unit tests cover the extracted persist decision (`_should_persist_audit`); the
integration tests interleave a mid-stream discard/sign via a respx side_effect
(the gateway call happens mid-stream, so a DB mutation there lands between
stream-start and the persist block)."""
import io
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env
from httpx import Response

from app.activities import _should_persist_audit
from app.config import settings
from app.db import SessionLocal
from app.models import Activity, SafetyDetection, SessionRecording

SEGS = {"segments": [{"start_ms": 0, "end_ms": 1500, "text": "a private disclosure"}]}


# --- the pure decision -------------------------------------------------------------------------

def test_should_persist_audit_still_draft_no_recording_writes():
    assert _should_persist_audit("draft", had_recording=False, recording_still_exists=False) == "write"


def test_should_persist_audit_still_draft_recording_alive_writes():
    assert _should_persist_audit("draft", had_recording=True, recording_still_exists=True) == "write"


def test_should_persist_audit_recording_discarded_mid_stream_writes_none():
    # discard-during-streaming wins: the purge is authoritative, write None not the accumulator
    assert _should_persist_audit("draft", had_recording=True, recording_still_exists=False) == "none"


def test_should_persist_audit_signed_or_deleted_skips():
    assert _should_persist_audit("signed", had_recording=False, recording_still_exists=False) == "skip"
    assert _should_persist_audit("amended", had_recording=True, recording_still_exists=True) == "skip"


# --- wired into the generate persist block -----------------------------------------------------

def _approved_recording_activity(c):
    cid = c.post("/v1/clients", json={"identifier": f"PG-{uuid.uuid4().hex[:6]}"}).json()["id"]
    c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": ""}},
    ).json()["id"]
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0",
           files={"audio": ("c.webm", io.BytesIO(b"AAAA"), "audio/webm")})
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        r = c.post(f"/v1/recordings/{rid}/finalize")
    assert r.status_code == 200
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 200
    return cid, aid, rid


def test_discard_during_streaming_wins_over_audit_persist(migrated_db):
    """The recording is discarded WHILE generation streams (simulated: the gateway-call
    side_effect deletes the recording row + nulls model_audit, exactly what the discard
    endpoint does). The persist block must not resurrect the transcript-bearing audit."""
    c = make_authed_client(migrated_db)
    _, aid, _rid = _approved_recording_activity(c)

    def discard_then_respond(request):
        from sqlalchemy import select

        with SessionLocal() as s:  # replicate DELETE /v1/recordings/{rid} mid-stream
            rec = s.scalar(select(SessionRecording).where(
                SessionRecording.activity_id == uuid.UUID(aid)))
            if rec is not None:
                s.delete(rec)
            a = s.get(Activity, uuid.UUID(aid))
            a.model_audit = None
            s.commit()
        return _env("Generated note body.")

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=discard_then_respond)
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()  # drive the stream + the post-stream persist

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.model_audit is None  # never resurrected
    # `aid` is still a draft (never signed) — fix wave, Important 1 (2026-08-02): "cleared"
    # would name a sign that never happened, so the server reports "unavailable" instead.
    assert c.get(f"/v1/activities/{aid}/audit").json() == {"status": "unavailable", "calls": []}


def test_sign_during_streaming_skips_content_persist(migrated_db):
    """The note is signed WHILE generation streams (simulated the same way). Sign's purge is
    authoritative: the persist block must not write draft content — ai_draft, model_audit,
    or fresh safety rows — back onto the signed row."""
    c = make_authed_client(migrated_db)
    _, aid, _rid = _approved_recording_activity(c)

    def sign_then_respond(request):
        from sqlalchemy import select

        with SessionLocal() as s:  # replicate POST .../sign mid-stream (transcript-derived path)
            rec = s.scalar(select(SessionRecording).where(
                SessionRecording.activity_id == uuid.UUID(aid)))
            if rec is not None:
                s.delete(rec)
            a = s.get(Activity, uuid.UUID(aid))
            a.final_content = "Signed final note."
            a.status = "signed"
            a.ai_draft = None
            a.model_audit = None
            s.commit()
        return _env("Generated note body with a private disclosure inside.")

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=sign_then_respond)
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.status == "signed"
        assert a.ai_draft is None          # not resurrected onto the signed row
        assert a.model_audit is None       # not resurrected
        assert a.final_content == "Signed final note."
        n_safety = s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).count()
        assert n_safety == 0               # no post-sign safety rows bypassing the ack gate
