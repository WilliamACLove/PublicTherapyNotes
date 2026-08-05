# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""C-1/C-2 honesty fixes (M2b-1 fix wave): transcript-derived content must not outlive sign.

- `activity.transcript_derived` is stamped at transcript APPROVAL (the moment the transcript
  becomes a generation source) and copied through amend.
- On sign of a transcript-derived note: in_note=False SafetyDetection rows (verbatim source
  excerpts NOT part of the note) are purged, ai_draft is nulled; the signed note itself and its
  acknowledged in-note safety record are preserved. Typed-only notes are byte-unchanged.
- The Tier-1 cloud pin (NFR-SEC-1) covers the mindmap route and the amended-note case.
All purge tests are non-vacuous: rows/values are proven to exist BEFORE the purge.
"""
import io
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env
from httpx import Response

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, SafetyDetection

SEGS = {"segments": [{"start_ms": 0, "end_ms": 1500, "text": "sometimes I think about suicide"},
                     {"start_ms": 1500, "end_ms": 3000, "text": "but the breathing helps"}]}


def _ready_recording(c, capture_text=""):
    cid = c.post("/v1/clients", json={"identifier": f"RET-{uuid.uuid4().hex[:6]}"}).json()["id"]
    c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP",
              "inputs": {"text": capture_text}},
    ).json()["id"]
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0",
           files={"audio": ("c.webm", io.BytesIO(b"AAAA"), "audio/webm")})
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        r = c.post(f"/v1/recordings/{rid}/finalize")
    assert r.status_code == 200 and r.json()["status"] == "ready_for_review"
    return cid, aid, rid


def _typed_activity(c, text="typed session account"):
    cid = c.post("/v1/clients", json={"identifier": f"TYP-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post(
        "/v1/activities",
        json={"client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text}},
    ).json()["id"]
    return cid, aid


def _flag(aid):
    with SessionLocal() as s:
        return s.get(Activity, uuid.UUID(aid)).transcript_derived


def _seed_note_state(aid, *, ai_draft, final_content, safety_rows):
    """Directly seed draft/safety state (acknowledged, so sign isn't blocked)."""
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.ai_draft = ai_draft
        a.final_content = final_content
        s.add(a)
        for span, in_note in safety_rows:
            s.add(SafetyDetection(
                activity_id=uuid.UUID(aid), category="suicidal_ideation", span_text=span,
                detected_by="lexicon", in_note=in_note, acknowledged=True,
            ))
        s.commit()


def _safety_spans(aid):
    with SessionLocal() as s:
        rows = s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).all()
        return {(r.span_text, r.in_note) for r in rows}


# --- transcript_derived lifecycle -------------------------------------------------------------

def test_approve_stamps_transcript_derived(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    assert _flag(aid) is False  # not before approval
    c.post(f"/v1/recordings/{rid}/approve")
    assert _flag(aid) is True
    # ...and it's served on the activity payload (the web pin reads it)
    assert c.get(f"/v1/activities/{aid}").json()["transcript_derived"] is True


def test_discard_before_approve_never_stamps_flag(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    assert c.delete(f"/v1/recordings/{rid}").status_code == 204
    assert _flag(aid) is False  # no transcript content ever entered generation
    assert c.get(f"/v1/activities/{aid}").json()["transcript_derived"] is False


def test_approve_then_discard_keeps_flag(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    assert c.delete(f"/v1/recordings/{rid}").status_code == 204
    assert _flag(aid) is True  # the draft was generated from the transcript


# --- sign purge (C-1) --------------------------------------------------------------------------

def test_sign_of_transcript_derived_note_purges_source_excerpts_and_ai_draft(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    _seed_note_state(
        aid,
        ai_draft="draft containing sometimes I think about suicide verbatim",
        final_content="Clinician-edited final note. Client denied active intent.",
        safety_rows=[
            ("sometimes I think about suicide", False),   # transcript excerpt NOT in the note
            ("denied active intent", True),               # acknowledged in-note safety record
        ],
    )
    # non-vacuous: both rows and the draft provably exist first
    assert _safety_spans(aid) == {
        ("sometimes I think about suicide", False),
        ("denied active intent", True),
    }
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200
    # the not-in-note transcript excerpt is gone; the in-note safety record is kept
    assert _safety_spans(aid) == {("denied active intent", True)}
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.ai_draft is None
        assert a.final_content == "Clinician-edited final note. Client denied active intent."
    # the API stops serving the purged excerpt on the signed note
    got = c.get(f"/v1/activities/{aid}").json()
    served = {d["span_text"] for d in (got["safety"] or {}).get("detections", [])}
    assert "sometimes I think about suicide" not in served
    assert got["ai_draft"] is None


def test_sign_with_no_final_content_falls_back_to_ai_draft_before_nulling(migrated_db):
    """Order matters: final_content = ai_draft must happen BEFORE ai_draft is nulled."""
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    _seed_note_state(aid, ai_draft="the generated note body", final_content=None, safety_rows=[])
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.final_content == "the generated note body"  # the signed note is preserved
        assert a.ai_draft is None


def test_sign_of_typed_only_note_is_byte_unchanged(migrated_db):
    """No recording, no transcript: today's semantics stay exactly as they were —
    ai_draft survives sign and in_note=False safety rows are kept."""
    c = make_authed_client(migrated_db)
    _, aid = _typed_activity(c)
    _seed_note_state(
        aid,
        ai_draft="typed-note draft",
        final_content="typed-note final",
        safety_rows=[("a worrying phrase", False), ("kept phrase", True)],
    )
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200
    assert _safety_spans(aid) == {("a worrying phrase", False), ("kept phrase", True)}
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.ai_draft == "typed-note draft"
        assert a.final_content == "typed-note final"


# --- amend copies the flag ---------------------------------------------------------------------

def test_amend_copies_transcript_derived_flag(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    _seed_note_state(aid, ai_draft="draft", final_content="final", safety_rows=[])
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    new = c.post(f"/v1/activities/{aid}/amend").json()
    assert new["transcript_derived"] is True  # an amended recorded note remains transcript-derived
    assert _flag(new["id"]) is True


def test_amend_of_typed_note_stays_unflagged(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _typed_activity(c)
    _seed_note_state(aid, ai_draft="draft", final_content="final", safety_rows=[])
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    new = c.post(f"/v1/activities/{aid}/amend").json()
    assert new["transcript_derived"] is False


# --- the cloud pin covers mindmap + the amended-note case (C-2) --------------------------------

_MINDMAP_CANDIDATE = (
    '{"category": "Beliefs", "label": "L", "quote": "but the breathing helps"}\n'
)


def test_mindmap_cloud_model_409_on_recorded_activity(migrated_db):
    """Pre-sign, recording row still exists: cloud mindmap must refuse (NFR-SEC-1)."""
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    with respx.mock:
        gw = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=_env(_MINDMAP_CANDIDATE)
        )
        r = c.post(f"/v1/activities/{aid}/mindmap?model=claude-sonnet-5")
    assert r.status_code == 409
    assert "equipment you control" in r.json()["detail"]
    assert not gw.called  # refused BEFORE any gateway call


def test_mindmap_cloud_model_409_on_amended_transcript_derived_note(migrated_db):
    """Post-sign the recording row is purged — the pin must hold via the flag on the
    amendment draft (rec-exists OR transcript_derived)."""
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    c.post(f"/v1/recordings/{rid}/approve")
    _seed_note_state(aid, ai_draft="draft", final_content="final", safety_rows=[])
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    new_id = c.post(f"/v1/activities/{aid}/amend").json()["id"]
    with respx.mock:
        gw = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=_env(_MINDMAP_CANDIDATE)
        )
        r = c.post(f"/v1/activities/{new_id}/mindmap?model=claude-sonnet-5")
    assert r.status_code == 409
    assert "equipment you control" in r.json()["detail"]
    assert not gw.called


def test_mindmap_local_generation_unaffected_on_recorded_activity(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c, capture_text="but the breathing helps")
    c.post(f"/v1/recordings/{rid}/approve")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=_env(_MINDMAP_CANDIDATE)
        )
        r = c.post(f"/v1/activities/{aid}/mindmap")  # no model => local, allowed
    assert r.status_code == 201


def test_generate_cloud_model_409_on_amended_transcript_derived_note(migrated_db):
    """The generate pin now also covers the amended case, where no recording row exists."""
    c = make_authed_client(migrated_db)
    # 2026-08-01 (Task 4): real capture text, not the default "" — the amended draft has no
    # recording row of its own, so an empty capture would trip the empty-source guard
    # (test_generate_empty_source.py) before generate() ever reaches the pin check this test
    # is actually exercising.
    _, aid, rid = _ready_recording(c, capture_text="she described the week")
    c.post(f"/v1/recordings/{rid}/approve")
    _seed_note_state(aid, ai_draft="draft", final_content="final", safety_rows=[])
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    new_id = c.post(f"/v1/activities/{aid}/amend").json()["id"]
    r = c.post(f"/v1/activities/{new_id}/generate?model=claude-sonnet-5")
    assert r.status_code == 409
    assert "equipment you control" in r.json()["detail"]
