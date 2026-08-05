# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2b-1 recording lifecycle: consent-gated creation, chunked encrypted upload, finalize ->
local transcription (NEVER the gateway), playback of retained audio. Purge/approve/sign live
in test_recording_review.py (Task 5)."""
import io
import uuid

import respx
from authhelper import make_authed_client
from fastapi.testclient import TestClient
from httpx import Response

from app.config import settings
from app.main import app

SEGS = {"segments": [{"start_ms": 0, "end_ms": 1500, "text": "hello"},
                     {"start_ms": 1500, "end_ms": 3000, "text": "world"}]}


def _seed(c, with_consent=True):
    cid = c.post("/v1/clients", json={"identifier": f"REC-{uuid.uuid4().hex[:6]}"}).json()["id"]
    if with_consent:
        assert c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"}).status_code == 201
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": ""}},
    ).json()["id"]
    return cid, aid


def _chunk(data=b"RIFFfake-audio-chunk"):
    return {"audio": ("c.webm", io.BytesIO(data), "audio/webm")}


def test_create_without_consent_409(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c, with_consent=False)
    r = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"})
    assert r.status_code == 409
    assert "consent" in r.json()["detail"].lower()


def test_create_after_revoke_409(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid = _seed(c)
    c.post(f"/v1/clients/{cid}/consent/revoke")
    assert c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).status_code == 409


def test_create_with_consent_then_duplicate_409(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    r = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "recording"
    assert body["activity_id"] == aid
    # one recording per activity (spec §3)
    assert c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).status_code == 409


def test_chunks_upload_and_idempotent_retry(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"AAAA")).status_code == 204
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"BBBB")).status_code == 204
    # a network-retry of the same seq is accepted without duplicating (idempotent)
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"BBBB")).status_code == 204
    from app.db import SessionLocal
    from app.models import RecordingChunk

    with SessionLocal() as s:
        rows = s.query(RecordingChunk).filter_by(recording_id=uuid.UUID(rid)).all()
        assert sorted(r.seq for r in rows) == [0, 1]


def test_chunk_seq_reuse_with_different_bytes_409(migrated_db):
    """A retried upload with identical bytes at the same seq is a genuine network retry
    (idempotent 204). But a DIFFERENT payload at an already-stored seq must never be
    silently dropped or silently overwritten -- it's a client bug and must fail loud."""
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"BBBB")).status_code == 204
    resp = c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"CCCCCCCC"))
    assert resp.status_code == 409

    from app.db import SessionLocal
    from app.models import RecordingChunk

    with SessionLocal() as s:
        rows = s.query(RecordingChunk).filter_by(recording_id=uuid.UUID(rid)).all()
        assert len(rows) == 1
        assert rows[0].seq == 1
        assert rows[0].size_bytes == len(b"BBBB")


def test_chunk_oversize_413_and_empty_400(migrated_db, monkeypatch):
    from app import recordings

    monkeypatch.setattr(recordings, "CHUNK_MAX_BYTES", 8)
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"123456789")).status_code == 413
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"")).status_code == 400


def test_chunks_encrypted_at_rest_when_key_set(migrated_db):
    """With the PHI key configured, the stored chunk column must not contain the raw audio
    bytes (base64 or raw). Mirrors test_encryption_at_rest.py's approach: flip the module
    cipher, write, read the raw column with SQL."""
    from cryptography.fernet import Fernet
    from sqlalchemy import text as sql_text

    from app import crypto
    from app.db import SessionLocal

    old = crypto._fernet
    crypto._fernet = Fernet(Fernet.generate_key())
    try:
        c = make_authed_client(migrated_db)
        _, aid = _seed(c)
        rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
        assert c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"SECRETAUDIO")).status_code == 204
        import base64
        with SessionLocal() as s:
            raw = s.execute(
                sql_text("SELECT audio FROM recording_chunk WHERE recording_id = :r"), {"r": rid}
            ).scalar_one()
        assert "SECRETAUDIO" not in raw
        assert base64.b64encode(b"SECRETAUDIO").decode() not in raw
    finally:
        crypto._fernet = old


def test_finalize_transcribes_locally_never_gateway(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"AAAA"))
    c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"BBBB"))
    with respx.mock:
        tx = respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        gw = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=Response(200))
        r = c.post(f"/v1/recordings/{rid}/finalize")
    assert r.status_code == 200
    assert r.json()["status"] == "ready_for_review"
    assert r.json()["segment_count"] == 2
    assert tx.called and not gw.called  # audio went to transcription, NEVER the gateway
    # the assembled audio is the chunks in seq order
    sent = tx.calls[0].request.content
    assert b"AAAA" in sent and b"BBBB" in sent
    assert sent.find(b"AAAA") < sent.find(b"BBBB")


def test_finalize_with_no_chunks_400(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(f"/v1/recordings/{rid}/finalize").status_code == 400


def test_finalize_service_down_sets_error_and_is_retryable(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"AAAA"))
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(500)
        )
        r = c.post(f"/v1/recordings/{rid}/finalize")
    assert r.status_code == 502
    st = c.get(f"/v1/activities/{aid}/recording").json()
    assert st["status"] == "error"
    # retry succeeds and replaces the error state
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        r2 = c.post(f"/v1/recordings/{rid}/finalize")
    assert r2.status_code == 200 and r2.json()["status"] == "ready_for_review"


def test_activity_recording_poll_and_absent_404(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    assert c.get(f"/v1/activities/{aid}/recording").status_code == 404
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    r = c.get(f"/v1/activities/{aid}/recording")
    assert r.status_code == 200 and r.json()["id"] == rid


def test_audio_playback_roundtrip(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"AAAA"))
    c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"BBBB"))
    r = c.get(f"/v1/recordings/{rid}/audio")
    assert r.status_code == 200
    assert r.content == b"AAAABBBB"
    assert r.headers["content-type"].startswith("audio/webm")


def test_audio_playback_range_request_206(migrated_db):
    """Safari's <audio> element probes with Range requests — a single open-ended range
    must get an honest 206 + Content-Range over the assembled bytes (I-3)."""
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"AAAA"))
    c.post(f"/v1/recordings/{rid}/chunks?seq=1", files=_chunk(b"BBBB"))
    r = c.get(f"/v1/recordings/{rid}/audio", headers={"Range": "bytes=2-"})
    assert r.status_code == 206
    assert r.content == b"AABBBB"
    assert r.headers["content-range"] == "bytes 2-7/8"
    assert r.headers["accept-ranges"] == "bytes"
    # a bounded range works too
    r2 = c.get(f"/v1/recordings/{rid}/audio", headers={"Range": "bytes=2-5"})
    assert r2.status_code == 206
    assert r2.content == b"AABB"
    assert r2.headers["content-range"] == "bytes 2-5/8"
    # unranged requests stay a plain 200 and now advertise range support
    full = c.get(f"/v1/recordings/{rid}/audio")
    assert full.status_code == 200
    assert full.content == b"AAAABBBB"
    assert full.headers["accept-ranges"] == "bytes"
    # an unsatisfiable range is refused honestly, never a silent full-body 200
    bad = c.get(f"/v1/recordings/{rid}/audio", headers={"Range": "bytes=999-"})
    assert bad.status_code == 416


def test_chunk_seq_reuse_same_size_different_bytes_409(migrated_db):
    """m2: a same-SIZE different-BYTES payload at a stored seq must 409 like any other
    mismatch — size alone must never make silent audio corruption pass as a retry."""
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"BBBB")).status_code == 204
    resp = c.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk(b"XXXX"))  # same len(4)
    assert resp.status_code == 409

    from app.db import SessionLocal
    from app.models import RecordingChunk

    with SessionLocal() as s:
        rows = s.query(RecordingChunk).filter_by(recording_id=uuid.UUID(rid)).all()
        assert len(rows) == 1
        assert rows[0].audio == b"BBBB"  # the stored audio is untouched


def test_create_recording_rejects_non_audio_and_oversize_mime(migrated_db):
    """m3: mime_type round-trips into playback Content-Type — bound it and require audio/*."""
    c = make_authed_client(migrated_db)
    _, aid = _seed(c)
    assert c.post(f"/v1/activities/{aid}/recording",
                  json={"mime_type": "video/mp4"}).status_code == 422
    assert c.post(f"/v1/activities/{aid}/recording",
                  json={"mime_type": "audio/" + "x" * 64}).status_code == 422
    # the real formats keep working
    assert c.post(f"/v1/activities/{aid}/recording",
                  json={"mime_type": "audio/mp4"}).status_code == 201


def test_recording_endpoints_cross_user_404(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    _, aid = _seed(a)
    rid = a.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert b.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).status_code == 404
    assert b.get(f"/v1/activities/{aid}/recording").status_code == 404
    assert b.post(f"/v1/recordings/{rid}/chunks?seq=0", files=_chunk()).status_code == 404
    assert b.post(f"/v1/recordings/{rid}/finalize").status_code == 404
    assert b.get(f"/v1/recordings/{rid}/audio").status_code == 404


def test_recording_requires_auth(migrated_db):
    c = TestClient(app)
    fake = uuid.uuid4()
    assert c.post(f"/v1/activities/{fake}/recording", json={"mime_type": "audio/webm"}).status_code == 401
    assert c.get(f"/v1/recordings/{fake}/audio").status_code == 401


def test_client_pending_recording_probe(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid = _seed(c)
    assert c.get(f"/v1/clients/{cid}/recording").status_code == 404
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    r = c.get(f"/v1/clients/{cid}/recording")
    assert r.status_code == 200
    assert r.json()["id"] == rid and r.json()["activity_id"] == aid


def test_client_pending_recording_probe_cross_user_404(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    cid, aid = _seed(a)
    a.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"})
    assert b.get(f"/v1/clients/{cid}/recording").status_code == 404
