# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The retention stamp: the durable record of what each purge did.

sign() records nothing today, so an absent source is indistinguishable from one that never
existed. Every test here proves the stamp says what actually happened — never what a current
preference would have done.
"""
import io
import uuid

import respx
from authhelper import make_authed_client
from httpx import Response

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, SessionRecording
from app.retention import (
    DESTRUCTION_OUTCOMES,
    SOURCE_KINDS,
    chain_activity_ids,
    purge_therapist_source,
    retention_stamp,
    stamp_retention,
)


def _draft(c, text="typed account"):
    cid = c.post("/v1/clients", json={"identifier": f"STAMP-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    return cid, aid


def test_source_kinds_and_destruction_outcomes_are_the_documented_sets():
    assert SOURCE_KINDS == ("therapist_source", "transcript")
    assert DESTRUCTION_OUTCOMES == ("purged_at_sign", "deleted_on_demand", "discarded_at_review")


def test_stamp_records_outcome_and_reader_returns_it(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        stamp_retention(a, "therapist_source", "kept")
        s.add(a)
        s.commit()
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert retention_stamp(a, "therapist_source") == {"outcome": "kept", "at": None}
        assert retention_stamp(a, "transcript") is None


def test_only_destruction_outcomes_carry_a_date(migrated_db):
    """`kept` and `never_existed` name no event — a date beside material that is still there
    would read as a deletion that never happened."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        stamp_retention(a, "therapist_source", "never_existed")
        stamp_retention(a, "transcript", "deleted_on_demand")
        s.add(a)
        s.commit()
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert retention_stamp(a, "therapist_source")["at"] is None
        assert retention_stamp(a, "transcript")["at"] is not None


def test_stamp_preserves_every_other_provenance_key(migrated_db):
    """provenance carries amends_id, provenance_map and safety. Rebuilding it carelessly
    would silently drop the safety scan_status the trust receipt renders."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.provenance = {"safety": {"scan_status": "lexicon_only"}, "model": "gemma"}
        s.add(a)
        s.commit()
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        stamp_retention(a, "therapist_source", "kept")
        s.add(a)
        s.commit()
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.provenance["safety"] == {"scan_status": "lexicon_only"}
        assert a.provenance["model"] == "gemma"
        assert a.provenance["retention"]["therapist_source"]["outcome"] == "kept"


def test_stamp_survives_a_session_boundary_on_the_encrypted_json_column(migrated_db):
    """EncryptedJSON does not track in-place mutation. A helper that mutated the nested dict
    instead of reassigning would pass in-process and persist nothing."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        stamp_retention(a, "transcript", "discarded_at_review")
        s.add(a)
        s.commit()
    with SessionLocal() as s:
        assert retention_stamp(s.get(Activity, uuid.UUID(aid)), "transcript")["outcome"] == "discarded_at_review"


def test_therapist_purge_stamps_every_row_in_the_chain(migrated_db):
    """The therapist purge is chain-scoped (trap A), so its stamp must be too: a version left
    unstamped would render 'no record' next to two siblings that name the same deletion."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed body."
        s.add(a)
        s.commit()
    c.post(f"/v1/activities/{aid}/sign")
    amended = c.post(f"/v1/activities/{aid}/amend").json()["id"]

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        ids = chain_activity_ids(s, a)
        assert len(ids) == 2, "chain must hold both versions before the purge"
        purge_therapist_source(s, ids, outcome="deleted_on_demand")
        s.commit()
    with SessionLocal() as s:
        for i in (uuid.UUID(aid), uuid.UUID(amended)):
            assert retention_stamp(s.get(Activity, i), "therapist_source")["outcome"] == "deleted_on_demand"


def _sign(c, aid, final="Signed body."):
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = final
        s.add(a)
        s.commit()
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200, r.text


def _set_workspace(c, **prefs):
    assert c.put("/v1/retention", json=prefs).status_code == 200


def _outcome(aid, source):
    with SessionLocal() as s:
        st = retention_stamp(s.get(Activity, uuid.UUID(aid)), source)
        return st["outcome"] if st else None


def _record(c, cid, aid):
    """Grant consent and start a recording on `aid`, returning its id.

    The brief's helper posted directly to `/v1/recordings` with an inline `consent` flag;
    the real endpoint is `POST /v1/activities/{id}/recording` and consent is a separate,
    standing record on the client (`app/consent.py`), so this matches
    `tests/test_recordings.py::_seed` / `tests/test_recording_review.py::_ready_recording`
    instead.
    """
    assert c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"}).status_code == 201
    return c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]


def test_sign_stamps_kept_when_the_capture_is_kept(migrated_db):
    c = make_authed_client(migrated_db)
    _set_workspace(c, retain_therapist_source=True)
    _, aid = _draft(c, text="what I typed")
    _sign(c, aid)
    assert _outcome(aid, "therapist_source") == "kept"


def test_sign_stamps_purged_at_sign_when_the_capture_is_destroyed(migrated_db):
    c = make_authed_client(migrated_db)
    _set_workspace(c, retain_therapist_source=False)
    _, aid = _draft(c, text="what I typed")
    _sign(c, aid)
    assert _outcome(aid, "therapist_source") == "purged_at_sign"


def test_sign_stamps_never_existed_when_nothing_was_typed_even_though_the_purge_ran(migrated_db):
    """A vacuous purge must not claim a destruction. With retain=false and no capture, the
    purge runs and deletes nothing — stamping 'purged_at_sign' would render 'you chose not to
    keep this' over material that was never there."""
    c = make_authed_client(migrated_db)
    _set_workspace(c, retain_therapist_source=False)
    _, aid = _draft(c, text="")
    _sign(c, aid)
    assert _outcome(aid, "therapist_source") == "never_existed"


def test_sign_stamps_never_existed_for_a_note_that_was_never_recorded(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    _sign(c, aid)
    assert _outcome(aid, "transcript") == "never_existed"


def test_discarding_a_recording_stamps_discarded_at_review(migrated_db):
    """discard_recording leaves NO trace on the activity — transcript_derived is set only by
    approve and is one-way. Without this stamp a discarded recording is indistinguishable
    from one that was never made."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _record(c, cid, aid)
    assert c.delete(f"/v1/recordings/{rid}").status_code == 204
    assert _outcome(aid, "transcript") == "discarded_at_review"


def test_sign_preserves_discarded_at_review_instead_of_overwriting_it(migrated_db):
    """She recorded, discarded, and signed without recording again. 'This note has no
    recording' would be true-but-misleading over a recording she deliberately destroyed."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _record(c, cid, aid)
    c.delete(f"/v1/recordings/{rid}")
    _sign(c, aid)
    assert _outcome(aid, "transcript") == "discarded_at_review"


def test_a_later_approved_recording_makes_sign_authoritative_again(migrated_db):
    """Discard then record again and approve: the note WAS built from the second recording,
    so sign's outcome replaces the earlier discard."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    first = _record(c, cid, aid)
    c.delete(f"/v1/recordings/{first}")
    second = _record(c, cid, aid)
    with SessionLocal() as s:
        rec = s.get(SessionRecording, uuid.UUID(second))
        rec.status = "ready_for_review"
        s.add(rec)
        s.commit()
    assert c.post(f"/v1/recordings/{second}/approve").status_code == 200
    _set_workspace(c, retain_transcript=True)
    _sign(c, aid)
    assert _outcome(aid, "transcript") == "kept"


def test_an_amendment_of_a_recorded_note_is_never_stamped_as_a_transcript_deletion(migrated_db):
    """The recording binds to the PARENT activity. The amendment is transcript_derived (the
    cloud pin must keep holding) but never held a recording of its own, so purging it must
    not claim a destruction that happened elsewhere or nowhere."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _record(c, cid, aid)
    with SessionLocal() as s:
        rec = s.get(SessionRecording, uuid.UUID(rid))
        rec.status = "ready_for_review"
        s.add(rec)
        s.commit()
    c.post(f"/v1/recordings/{rid}/approve")
    _set_workspace(c, retain_transcript=True)
    _sign(c, aid)
    amended = c.post(f"/v1/activities/{aid}/amend").json()["id"]
    _set_workspace(c, retain_transcript=False)
    _sign(c, amended, final="Amended body.")

    assert _outcome(amended, "transcript") == "never_existed"
    assert _outcome(aid, "transcript") == "kept", "the parent's kept recording is untouched"


SEGS = {"segments": [{"start_ms": 0, "end_ms": 1500, "text": "hello"}]}


def _approve(c, cid, aid):
    """Grant consent, record a chunk, finalize, and approve. Returns the recording id.

    `approve_recording` sets `activity.transcript_derived = True` unconditionally and NEVER
    resets it (see app/recordings.py:347-354) — the flag that makes `purge_transcript_source`'s
    `transcript_derived` guard NOT skip this activity even after the recording is later
    discarded, which is exactly the case these tests reproduce.
    """
    assert c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"}).status_code == 201
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    assert c.post(
        f"/v1/recordings/{rid}/chunks?seq=0",
        files={"audio": ("c.webm", io.BytesIO(b"AAAA"), "audio/webm")},
    ).status_code == 204
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        r = c.post(f"/v1/recordings/{rid}/finalize")
    assert r.status_code == 200 and r.json()["status"] == "ready_for_review"
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 200
    return rid


def test_approved_recording_discarded_before_sign_stamps_discarded_at_review(migrated_db):
    """Reviewer-reproduced regression: approve sets transcript_derived permanently, so a later
    discard leaves `purge_transcript_source`'s guard open at sign — the purge runs for real
    (there IS transcript-derived residue to clean up) and, left uncorrected, its own
    `purged_at_sign` stamp clobbers `discard_recording`'s earlier `discarded_at_review`, and
    record_sign_outcomes' old post-purge read then "corrects" that clobber to `never_existed`.
    Both are false: the recording was made, approved, used, and destroyed BEFORE sign — not by
    a purge that ran because she chose not to keep it, and not never made at all."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _approve(c, cid, aid)
    # Non-vacuous: prove the approval really landed before asserting anything about discard.
    assert c.get(f"/v1/activities/{aid}").json()["transcript_derived"] is True
    assert c.delete(f"/v1/recordings/{rid}").status_code == 204
    assert _outcome(aid, "transcript") == "discarded_at_review"
    _sign(c, aid)  # default retain_transcript=False — the purge DOES run, non-vacuously
    assert _outcome(aid, "transcript") == "discarded_at_review"


def test_discarding_a_recording_after_sign_is_refused(migrated_db):
    """Finding 2: discard_recording has no activity-status gate, so discarding a KEPT
    recording on an already-signed note would overwrite its correct `kept` stamp with
    `discarded_at_review` — misdating a post-sign deletion as one that happened before review.
    Refused with 409, matching create_recording's own draft-only gate; the stamp and the
    recording itself must be untouched by the refusal."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _approve(c, cid, aid)
    _set_workspace(c, retain_transcript=True)
    _sign(c, aid)
    # Non-vacuous: the recording survives a "kept" sign, and the stamp says so.
    assert c.get(f"/v1/activities/{aid}/recording").status_code == 200
    assert _outcome(aid, "transcript") == "kept"
    assert c.delete(f"/v1/recordings/{rid}").status_code == 409
    assert c.get(f"/v1/activities/{aid}/recording").status_code == 200, "refused discard must not delete it"
    assert _outcome(aid, "transcript") == "kept", "refused discard must not touch the stamp"
