# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""`amend` must scan the RETAINED transcript, not only the typed capture.

The over-claim this closes: `amend`'s deterministic lexicon floor ran over `inputs["text"]`
alone. On a recorded note whose transcript the therapist chose to KEEP, the transcript — which
is where the client's own words live, and therefore where a safety-relevant statement is most
likely to be — was never scanned, yet the amendment still stamped
`provenance.safety.scan_status = "lexicon_only"`, which reads as "the deterministic pass ran
over the session material."

`generate` has always joined the approved transcript into the same seam (activities.py, "The
APPROVED transcript joins the typed capture as generation source"). `amend` did not. That
asymmetry was invisible until retention slice 1 made keeping a transcript possible — before it,
sign always purged the transcript and the mixed case could not exist.

NOTE the deliberate limit, unchanged here: `amend_checkable` (retention.py) still returns False
for a transcript-derived note, because amend's VERIFICATION corpus still does not join the
transcript. Those are two different claims, and each is now honest about its own coverage;
closing the verification half is tracked separately and needs its own design."""
import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import Activity, SafetyDetection, SessionRecording, TranscriptSegment

# Trips SAFETY_LEXICON["suicidal_ideation"] (r"\bbetter\s+off\s+(dead|without\s+me)\b").
# Client's own words, of the kind that appear in a transcript and not in a clinical note.
IN_TRANSCRIPT = "I keep thinking everyone would be better off without me."
# Trips self_harm, and lives in the therapist's typed capture instead.
TYPED = "she said she wanted to hurt herself"


def _client(c):
    return c.post("/v1/clients", json={"identifier": f"ATS-{uuid.uuid4().hex[:6]}"}).json()["id"]


def _recorded_note(c, cid, *, typed: str, transcript: str | None, retain_transcript: bool):
    """A signed, recorded note — transcript kept or purged per `retain_transcript`."""
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": typed},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Client reported distress. Safety plan reviewed."
        if transcript is not None:
            a.transcript_derived = True   # approve_recording sets this one-way in the real flow
            rec = SessionRecording(activity_id=a.id, mime_type="audio/webm", status="approved")
            s.add(rec)
            s.flush()
            s.add(TranscriptSegment(recording_id=rec.id, seq=0, start_ms=0, end_ms=4000, text=transcript))
        s.add(a)
        s.commit()
    # Retention is resolved at sign; the transcript survives only when the decision says keep.
    assert c.put("/v1/retention", json={
        "retain_therapist_source": True, "retain_transcript": retain_transcript
    }).status_code == 200
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    return aid


def _detections(activity_id: str):
    with SessionLocal() as s:
        return s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(activity_id)).all()


def test_a_retained_transcript_is_scanned_when_nothing_was_typed(migrated_db):
    """The whole point of keeping a transcript is that it is still there. A scan that skips it
    reports "not_run" over material sitting in the database."""
    c = make_authed_client(migrated_db)
    aid = _recorded_note(c, _client(c), typed="", transcript=IN_TRANSCRIPT, retain_transcript=True)

    with SessionLocal() as s:  # setup must be real: the transcript really did survive sign
        rec = s.query(SessionRecording).filter_by(activity_id=uuid.UUID(aid)).one()
        assert s.query(TranscriptSegment).filter_by(recording_id=rec.id).count() == 1

    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.status_code == 201
    assert new.json()["provenance"]["safety"]["scan_status"] == "lexicon_only"
    rows = _detections(new.json()["id"])
    assert [r.category for r in rows] == ["suicidal_ideation"]
    assert rows[0].detected_by == "lexicon"


def test_the_mixed_case_scans_both_sources(migrated_db):
    """The reported defect: she typed something AND the transcript was kept, so the amendment
    claimed "lexicon_only" — truthfully, for the typed half only, while the client's own words
    went unread."""
    c = make_authed_client(migrated_db)
    aid = _recorded_note(c, _client(c), typed=TYPED, transcript=IN_TRANSCRIPT, retain_transcript=True)

    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.status_code == 201
    assert new.json()["provenance"]["safety"]["scan_status"] == "lexicon_only"
    found = {r.category for r in _detections(new.json()["id"])}
    assert found == {"self_harm", "suicidal_ideation"}, "both sources must be scanned, not one"


def test_a_purged_transcript_is_not_invented(migrated_db):
    """She chose NOT to keep it, so sign destroyed it. The scan may only cover what survives —
    reporting a detection here would mean reading material the product promised was gone."""
    c = make_authed_client(migrated_db)
    aid = _recorded_note(c, _client(c), typed="", transcript=IN_TRANSCRIPT, retain_transcript=False)

    with SessionLocal() as s:  # setup must be real: the transcript really is gone
        assert s.query(SessionRecording).filter_by(activity_id=uuid.UUID(aid)).count() == 0

    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.json()["provenance"]["safety"]["scan_status"] == "not_run"
    assert _detections(new.json()["id"]) == []


def test_a_typed_only_note_is_byte_unchanged(migrated_db):
    """No recording anywhere near this one — the existing behaviour must not move."""
    c = make_authed_client(migrated_db)
    cid = _client(c)
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": TYPED},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200

    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.json()["provenance"]["safety"]["scan_status"] == "lexicon_only"
    assert [r.category for r in _detections(new.json()["id"])] == ["self_harm"]


def test_an_unapproved_recording_is_not_scanned(migrated_db):
    """Mirrors `generate`, which joins the APPROVED transcript only: an unreviewed transcript is
    raw ASR the clinician has not stood behind, and amend must not treat it as session material."""
    c = make_authed_client(migrated_db)
    cid = _client(c)
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": ""},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    # Attached AFTER sign so the sign-time recording guard (which 409s on an unapproved
    # recording) is not what this test is measuring.
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        rec = SessionRecording(activity_id=a.id, mime_type="audio/webm", status="ready_for_review")
        s.add(rec)
        s.flush()
        s.add(TranscriptSegment(recording_id=rec.id, seq=0, start_ms=0, end_ms=4000, text=IN_TRANSCRIPT))
        s.commit()

    new = c.post(f"/v1/activities/{aid}/amend")
    assert new.json()["provenance"]["safety"]["scan_status"] == "not_run"
    assert _detections(new.json()["id"]) == []


def test_amending_an_amendment_still_finds_the_transcript(migrated_db):
    """A `SessionRecording` binds ONCE, to the activity that existed when recording started, so
    an amendment never has one of its own — even though `transcript_derived` is copied onto it.
    An activity-scoped lookup would find nothing from the second amendment onward and quietly
    resume claiming a pass it never ran, which is the same defect one version deeper."""
    c = make_authed_client(migrated_db)
    aid = _recorded_note(c, _client(c), typed="", transcript=IN_TRANSCRIPT, retain_transcript=True)

    first = c.post(f"/v1/activities/{aid}/amend").json()["id"]
    with SessionLocal() as s:  # setup must be real: the amendment has no recording of its own
        a = s.get(Activity, uuid.UUID(first))
        assert a.transcript_derived is True
        assert s.query(SessionRecording).filter_by(activity_id=a.id).count() == 0
        a.final_content = "Amended note body."
        s.add(a)
        s.commit()
    _acknowledge_all(c, first)
    assert c.post(f"/v1/activities/{first}/sign").status_code == 200

    second = c.post(f"/v1/activities/{first}/amend")
    assert second.status_code == 201
    assert second.json()["provenance"]["safety"]["scan_status"] == "lexicon_only"
    assert [r.category for r in _detections(second.json()["id"])] == ["suicidal_ideation"]


def _acknowledge_all(c, activity_id: str):
    """Clear the safety gate so a test can get past sign. Not incidental plumbing: surfacing a
    detection is exactly what makes sign refuse until the clinician has seen it."""
    for det in _detections(activity_id):
        r = c.post(f"/v1/activities/{activity_id}/safety/{det.id}/acknowledge")
        assert r.status_code == 200, r.text


def test_a_transcript_only_statement_now_blocks_sign_until_acknowledged(migrated_db):
    """The consequence that matters clinically. Before the fix, a risk statement that existed
    ONLY in the retained transcript produced no detection on the amendment, so the amendment
    sailed through sign with the safety gate never engaging — the gate was intact, it simply had
    nothing to hold. Now it holds."""
    c = make_authed_client(migrated_db)
    aid = _recorded_note(c, _client(c), typed="", transcript=IN_TRANSCRIPT, retain_transcript=True)
    new_id = c.post(f"/v1/activities/{aid}/amend").json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(new_id))
        a.final_content = "Amended note body."
        s.add(a)
        s.commit()

    blocked = c.post(f"/v1/activities/{new_id}/sign")
    assert blocked.status_code == 409
    assert "unacknowledged safety" in blocked.json()["detail"]

    _acknowledge_all(c, new_id)
    assert c.post(f"/v1/activities/{new_id}/sign").status_code == 200
