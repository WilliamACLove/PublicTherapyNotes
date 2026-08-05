# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2b-1 review/approve/purge + Tier-1 pin. The ephemeral lifecycle, proven non-vacuously:
audio chunks exist -> approve -> gone; segments exist -> sign/delete -> gone; a recording
pins its note to local models."""
import io
import json
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env
from httpx import Response

from app.config import settings
from app.db import SessionLocal
from app.models import RecordingChunk, SessionRecording, TranscriptSegment

SEGS = {"segments": [{"start_ms": 0, "end_ms": 1500, "text": "I felt calmer this week"},
                     {"start_ms": 1500, "end_ms": 3000, "text": "we tried the breathing exercise"}]}


def _ready_recording(c, capture_text=""):
    """client(+consent) -> activity -> recording -> 2 chunks -> finalize => ready_for_review."""
    cid = c.post("/v1/clients", json={"identifier": f"REV-{uuid.uuid4().hex[:6]}"}).json()["id"]
    c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": capture_text}},
    ).json()["id"]
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    for i, blob in enumerate((b"AAAA", b"BBBB")):
        c.post(f"/v1/recordings/{rid}/chunks?seq={i}",
               files={"audio": ("c.webm", io.BytesIO(blob), "audio/webm")})
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        r = c.post(f"/v1/recordings/{rid}/finalize")
    assert r.status_code == 200 and r.json()["status"] == "ready_for_review"
    return cid, aid, rid


def _chunk_count(rid):
    with SessionLocal() as s:
        return s.query(RecordingChunk).filter_by(recording_id=uuid.UUID(rid)).count()


def _segment_count(rid):
    with SessionLocal() as s:
        return s.query(TranscriptSegment).filter_by(recording_id=uuid.UUID(rid)).count()


def test_segments_list_and_edit_overwrites(migrated_db):
    c = make_authed_client(migrated_db)
    _, _, rid = _ready_recording(c)
    segs = c.get(f"/v1/recordings/{rid}/segments").json()
    assert [s["text"] for s in segs] == ["I felt calmer this week", "we tried the breathing exercise"]
    assert all(s["edited"] is False for s in segs)
    sid = segs[0]["id"]
    r = c.patch(f"/v1/segments/{sid}", json={"text": "I felt much calmer this week"})
    assert r.status_code == 200
    assert r.json()["text"] == "I felt much calmer this week"
    assert r.json()["edited"] is True
    # overwritten, not versioned (spec §3)
    again = c.get(f"/v1/recordings/{rid}/segments").json()
    assert again[0]["text"] == "I felt much calmer this week"


def test_approve_purges_audio_nonvacuously(migrated_db):
    c = make_authed_client(migrated_db)
    _, _aid, rid = _ready_recording(c)
    assert _chunk_count(rid) == 2  # audio provably exists first
    r = c.post(f"/v1/recordings/{rid}/approve")
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert _chunk_count(rid) == 0  # ...and is provably gone
    assert c.get(f"/v1/recordings/{rid}/audio").status_code == 404
    # transcript survives approval (it feeds generation until sign)
    assert _segment_count(rid) == 2


def test_approve_requires_ready_state(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"REV-{uuid.uuid4().hex[:6]}"}).json()["id"]
    c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": ""}},
    ).json()["id"]
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 409  # still 'recording'


def test_discard_purges_everything(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    assert _chunk_count(rid) == 2 and _segment_count(rid) == 2
    assert c.delete(f"/v1/recordings/{rid}").status_code == 204
    assert _chunk_count(rid) == 0 and _segment_count(rid) == 0
    assert c.get(f"/v1/activities/{aid}/recording").status_code == 404
    # discard-and-re-record is allowed (spec §3)
    assert c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).status_code == 201


def test_sign_refuses_while_recording_unapproved(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, _rid = _ready_recording(c)
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 409
    assert "approve or discard" in r.json()["detail"].lower()


def test_sign_purges_transcript_nonvacuously(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    assert _segment_count(rid) == 2  # transcript provably exists first
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200
    assert _segment_count(rid) == 0
    with SessionLocal() as s:  # the whole recording row is gone — nothing session-derived remains
        assert s.query(SessionRecording).filter_by(id=uuid.UUID(rid)).count() == 0


def test_delete_draft_purges_recording_and_segments(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    assert _chunk_count(rid) == 2 and _segment_count(rid) == 2
    assert c.delete(f"/v1/activities/{aid}").status_code == 204
    assert _chunk_count(rid) == 0 and _segment_count(rid) == 0


def test_generate_refuses_cloud_model_with_recording(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    r = c.post(f"/v1/activities/{aid}/generate?model=gpt-large:cloud")
    assert r.status_code == 409
    assert "equipment you control" in r.json()["detail"]
    # claude-* is equally refused
    r2 = c.post(f"/v1/activities/{aid}/generate?model=claude-sonnet-5")
    assert r2.status_code == 409
    assert "equipment you control" in r2.json()["detail"]


def test_generate_refuses_cloud_default_model_with_recording(migrated_db, monkeypatch):
    """The pin must guard the RESOLVED model, not just the request param — even if the
    server default is (mis)configured to a cloud model, a recorded-session note must
    still refuse, with no ?model= override needed to trigger it."""
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    monkeypatch.setattr(settings, "default_model", "claude-sonnet-5")
    r = c.post(f"/v1/activities/{aid}/generate")  # no ?model= at all
    assert r.status_code == 409
    assert "equipment you control" in r.json()["detail"]


def test_generate_includes_approved_transcript_as_source(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c, capture_text="typed observation")
    c.post(f"/v1/recordings/{rid}/approve")
    with respx.mock:
        gw = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=_env("Client reported progress.")
        )
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()
    prompt = json.loads(gw.calls[0].request.content)["prompt"]
    assert "typed observation" in prompt
    assert "Session transcript (reviewed by clinician)" in prompt
    assert "I felt calmer this week" in prompt


def test_generate_excludes_unapproved_transcript(migrated_db):
    """An unreviewed transcript must NOT feed generation — review is the honesty gate."""
    c = make_authed_client(migrated_db)
    _, aid, _rid = _ready_recording(c, capture_text="typed observation")  # NOT approved
    with respx.mock:
        gw = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=_env("Client reported progress.")
        )
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()
    prompt = json.loads(gw.calls[0].request.content)["prompt"]
    assert "I felt calmer this week" not in prompt


def test_review_endpoints_cross_user_404(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    _, _aid, rid = _ready_recording(a)
    sid = a.get(f"/v1/recordings/{rid}/segments").json()[0]["id"]
    assert b.get(f"/v1/recordings/{rid}/segments").status_code == 404
    assert b.patch(f"/v1/segments/{sid}", json={"text": "x"}).status_code == 404
    assert b.post(f"/v1/recordings/{rid}/approve").status_code == 404
    assert b.delete(f"/v1/recordings/{rid}").status_code == 404


def test_discard_purges_transcript_from_model_audit(migrated_db):
    """Discard must clear the note's model_audit trail too — otherwise the transcript
    (copied verbatim into the generation prompt) survives inside GET .../audit even
    after the recording that produced it has been "destroyed"."""
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=_env("Client reported progress.")
        )
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200
        r.read()
    before = c.get(f"/v1/activities/{aid}/audit")
    assert before.status_code == 200 and before.json()["status"] == "available"
    assert c.delete(f"/v1/recordings/{rid}").status_code == 204
    after = c.get(f"/v1/activities/{aid}/audit")
    assert after.status_code == 200
    # `aid` is still a draft (never signed) — fix wave, Important 1 (2026-08-02): "cleared"
    # would name a sign that never happened, so the server reports "unavailable" instead.
    assert after.json() == {"status": "unavailable", "calls": []}
