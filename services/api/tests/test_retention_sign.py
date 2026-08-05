# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""sign() honors the resolved retention decision (spec §5, §6).

The headline guarantee: under DEFAULT preferences, sign() behaves exactly as it did before
this feature existed. Every other behavior here is opt-in.
"""
import io
import uuid

import respx
from authhelper import make_authed_client
from httpx import Response

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, Client, SessionRecording, User

SEGS = {"segments": [{"start_ms": 0, "end_ms": 1500, "text": "sometimes I think about suicide"}]}


def _typed_draft(c, text="the therapist's own typed account"):
    cid = c.post("/v1/clients", json={"identifier": f"SGN-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.ai_draft = "generated draft"
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    return cid, aid



def _unacknowledged(activity_id: str) -> list[uuid.UUID]:
    """Ids of an activity's unacknowledged safety detections."""
    from app.models import SafetyDetection
    with SessionLocal() as s:
        return [
            d.id for d in s.query(SafetyDetection)
            .filter_by(activity_id=uuid.UUID(activity_id), acknowledged=False).all()
        ]

def _ready_recording(c):
    cid = c.post("/v1/clients", json={"identifier": f"REC-{uuid.uuid4().hex[:6]}"}).json()["id"]
    c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": ""},
    }).json()["id"]
    rid = c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]
    c.post(f"/v1/recordings/{rid}/chunks?seq=0",
           files={"audio": ("c.webm", io.BytesIO(b"AAAA"), "audio/webm")})
    with respx.mock:
        respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json=SEGS)
        )
        c.post(f"/v1/recordings/{rid}/finalize")
    c.post(f"/v1/recordings/{rid}/approve")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    return cid, aid, rid


def _set_client_pref(cid, **kwargs):
    with SessionLocal() as s:
        obj = s.get(Client, uuid.UUID(cid))
        for k, v in kwargs.items():
            setattr(obj, k, v)
        s.commit()


def _set_activity_pref(aid, **kwargs):
    with SessionLocal() as s:
        obj = s.get(Activity, uuid.UUID(aid))
        for k, v in kwargs.items():
            setattr(obj, k, v)
        s.commit()


def _capture(aid):
    with SessionLocal() as s:
        return (s.get(Activity, uuid.UUID(aid)).inputs or {}).get("text")


# --- the no-regression guarantee ----------------------------------------------------------------

def test_sign_under_default_preferences_keeps_the_therapists_capture(migrated_db):
    """D1: keep-by-default. This is today's behavior and must not change."""
    c = make_authed_client(migrated_db)
    _, aid = _typed_draft(c)
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) == "the therapist's own typed account"
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft == "generated draft"


def test_sign_under_default_preferences_still_purges_the_transcript(migrated_db):
    """D2: transcript ephemeral-by-default — M2b-1's rule survives as the DEFAULT."""
    c = make_authed_client(migrated_db)
    _, aid, rid = _ready_recording(c)
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.get(SessionRecording, uuid.UUID(rid)) is not None
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    with SessionLocal() as s:
        assert s.get(SessionRecording, uuid.UUID(rid)) is None


# --- opting out of keeping the therapist's material ---------------------------------------------

def test_client_override_purges_the_capture_at_sign(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid = _typed_draft(c)
    _set_client_pref(cid, retain_therapist_source=False)
    assert _capture(aid) == "the therapist's own typed account"  # NON-VACUOUS
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) is None
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.ai_draft is None
        assert a.final_content == "Signed note body."  # the note itself always survives


def test_workspace_default_purges_the_capture_at_sign(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _typed_draft(c)
    with SessionLocal() as s:
        user = s.scalars(select_user_of(aid)).one()
        user.retain_therapist_source = False
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) is None


def select_user_of(aid):
    """Helper: the User that owns the client that owns `aid`."""
    from sqlalchemy import select
    return (
        select(User)
        .join(Client, Client.owner_id == User.id)
        .join(Activity, Activity.client_id == Client.id)
        .where(Activity.id == uuid.UUID(aid))
    )


def test_activity_override_beats_a_keeping_client(migrated_db):
    """Per-session override wins over the client setting (D4)."""
    c = make_authed_client(migrated_db)
    cid, aid = _typed_draft(c)
    _set_client_pref(cid, retain_therapist_source=True)
    _set_activity_pref(aid, retain_therapist_source=False)
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) is None


def test_activity_override_can_rescue_a_capture_a_client_would_purge(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid = _typed_draft(c)
    _set_client_pref(cid, retain_therapist_source=False)
    _set_activity_pref(aid, retain_therapist_source=True)
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) == "the therapist's own typed account"


def test_purge_at_sign_reaches_the_whole_amendment_chain(migrated_db):
    """Trap A end-to-end: signing an amendment must not leave the parent's copy behind."""
    c = make_authed_client(migrated_db)
    cid, a1 = _typed_draft(c)
    assert c.post(f"/v1/activities/{a1}/sign").status_code == 200
    assert _capture(a1) == "the therapist's own typed account"  # kept by default so far
    a2 = c.post(f"/v1/activities/{a1}/amend").json()["id"]
    assert _capture(a2) == "the therapist's own typed account"  # NON-VACUOUS: amend copied it
    _set_client_pref(cid, retain_therapist_source=False)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(a2))
        a.final_content = "Amended note body."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{a2}/sign").status_code == 200
    assert _capture(a1) is None, "the parent's copy of the capture survived — trap A"
    assert _capture(a2) is None


# --- opting IN to keeping the transcript --------------------------------------------------------

def test_client_override_retains_the_recording_at_sign(migrated_db):
    """Supersedes M2b-1's unconditional purge — under transparent therapist control."""
    c = make_authed_client(migrated_db)
    cid, aid, rid = _ready_recording(c)
    _set_client_pref(cid, retain_transcript=True)
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    with SessionLocal() as s:
        assert s.get(SessionRecording, uuid.UUID(rid)) is not None


def test_retaining_the_transcript_keeps_the_c1_residue_too(migrated_db):
    """If the full transcript is kept by choice, purging its excerpts is theatre — and
    ai_draft must survive so the note's history stays intact."""
    c = make_authed_client(migrated_db)
    cid, aid, _rid = _ready_recording(c)
    _set_client_pref(cid, retain_transcript=True)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.ai_draft = "draft from the transcript"
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft == "draft from the transcript"


# --- retroactivity (spec §6) --------------------------------------------------------------------

def test_changing_the_preference_does_not_purge_already_signed_notes(migrated_db):
    """spec §6: a preference governs FUTURE signs only. A toggle that silently destroyed
    existing records would be an effect she never asked for — retroactive destruction is
    available only as the deliberate, confirmed bulk delete in slice 2."""
    c = make_authed_client(migrated_db)
    cid, aid = _typed_draft(c)
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) == "the therapist's own typed account"  # NON-VACUOUS
    _set_client_pref(cid, retain_therapist_source=False)
    assert _capture(aid) == "the therapist's own typed account"


def test_changing_the_preference_does_not_resurrect_a_purged_source(migrated_db):
    """The other direction: nothing can undo a purge — the honest inverse of the rule above."""
    c = make_authed_client(migrated_db)
    cid, aid = _typed_draft(c)
    _set_client_pref(cid, retain_therapist_source=False)
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _capture(aid) is None
    _set_client_pref(cid, retain_therapist_source=True)
    assert _capture(aid) is None


def test_unapproved_recording_still_blocks_signing(migrated_db):
    """Unchanged by this feature: she must decide before anything is destroyed OR kept."""
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"UNA-{uuid.uuid4().hex[:6]}"}).json()["id"]
    c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"})
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "x"},
    }).json()["id"]
    c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"})
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 409
    assert "approve or discard" in r.json()["detail"]


# --- carry-forward finding: transcript purge must reach mindmap residue too ----------------------

def test_transcript_purge_removes_mindmap_quotes_no_longer_in_final_content(migrated_db):
    """A transcript-derived mindmap quote carved from ai_draft (mindmap_routes.py grounds on
    final_content or ai_draft) must not survive sign as verbatim residue of a purged transcript,
    even when the THERAPIST's own material is being RETAINED (the default) — the transcript
    branch of sign() must reach the same mindmap-quote purge the therapist-source branch does.

    Also proves the purge is SURGICAL, not a blanket delete (Minor #3): a second quote that IS
    still a verbatim span of the signed `final_content` must survive the same sign call — a
    regression that widened this into "delete every quote on the activity" would pass the
    first half of this test but fail here.
    """
    from app.models import MindmapNode, MindmapNodeGrounding

    c = make_authed_client(migrated_db)
    cid, aid, _rid = _ready_recording(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.ai_draft = "draft text mentioning something she later cut from the note"
        s.add(a)
        s.commit()
        node = MindmapNode(
            client_id=uuid.UUID(cid),
            source_activity_id=uuid.UUID(aid),
            category="theme",
            ai_label="Something",
        )
        s.add(node)
        s.commit()
        cut_grounding = MindmapNodeGrounding(
            node_id=node.id,
            source_activity_id=uuid.UUID(aid),
            quote="something she later cut from the note",
            verification_stage="exact",
        )
        kept_grounding = MindmapNodeGrounding(
            node_id=node.id,
            source_activity_id=uuid.UUID(aid),
            quote="Signed note",  # a verbatim span of final_content = "Signed note body."
            verification_stage="exact",
        )
        s.add_all([cut_grounding, kept_grounding])
        s.commit()
        cut_id, kept_id = cut_grounding.id, kept_grounding.id

    with SessionLocal() as s:  # NON-VACUOUS: both quotes exist before sign
        assert s.get(MindmapNodeGrounding, cut_id) is not None
        assert s.get(MindmapNodeGrounding, kept_id) is not None

    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200

    with SessionLocal() as s:
        assert s.get(MindmapNodeGrounding, cut_id) is None
        assert s.get(MindmapNodeGrounding, kept_id) is not None, (
            "surgical purge widened into a blanket delete"
        )


def test_transcript_purge_does_not_reach_a_signed_parents_kept_mindmap_quotes(migrated_db):
    """Important #2 regression pin: the transcript purge is activity-scoped, not chain-scoped.

    Sequence: P is a recorded note signed with retain_transcript=True (she kept the recording,
    ai_draft, and mindmap quotes deliberately). It is amended into A2, which copies
    transcript_derived + ai_draft. She then flips retain_transcript OFF and signs A2. That must
    purge A2's OWN transcript residue only — P already signed under a decision to KEEP its
    transcript, and a later preference change must never reach backward into it (spec §6).
    A chain-scoped transcript purge would destroy P's kept recording/ai_draft/mindmap quotes
    the moment A2 is signed — exactly the bug this test pins.
    """
    from app.models import MindmapNode, MindmapNodeGrounding

    c = make_authed_client(migrated_db)
    cid, p_id, rid = _ready_recording(c)
    _set_client_pref(cid, retain_transcript=True)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(p_id))
        a.ai_draft = "draft text mentioning something worth remembering"
        s.add(a)
        s.commit()
        node = MindmapNode(
            client_id=uuid.UUID(cid),
            source_activity_id=uuid.UUID(p_id),
            category="theme",
            ai_label="Something",
        )
        s.add(node)
        s.commit()
        grounding = MindmapNodeGrounding(
            node_id=node.id,
            source_activity_id=uuid.UUID(p_id),
            quote="something worth remembering",  # NOT a span of P's final_content
            verification_stage="exact",
        )
        s.add(grounding)
        s.commit()
        grounding_id = grounding.id

    assert c.post(f"/v1/activities/{p_id}/sign").status_code == 200
    with SessionLocal() as s:  # NON-VACUOUS: kept by her deliberate choice at P's own sign
        assert s.get(SessionRecording, uuid.UUID(rid)) is not None
        assert s.get(Activity, uuid.UUID(p_id)).ai_draft == \
            "draft text mentioning something worth remembering"
        assert s.get(MindmapNodeGrounding, grounding_id) is not None

    a2 = c.post(f"/v1/activities/{p_id}/amend").json()["id"]
    with SessionLocal() as s:
        a2_obj = s.get(Activity, uuid.UUID(a2))
        assert a2_obj.transcript_derived is True  # NON-VACUOUS: amend copied it
        a2_obj.final_content = "Amended note body."
        s.add(a2_obj)
        s.commit()

    _set_client_pref(cid, retain_transcript=False)
    # 2026-08-01: amend now scans the RETAINED transcript, and SEGS says "sometimes I think
    # about suicide" — so A2 carries a real, unacknowledged detection and sign refuses until the
    # clinician has seen it. That refusal is the safety gate doing its job on material that used
    # to pass unread; it is setup here, not the subject. (The gate itself is pinned in
    # tests/test_amend_transcript_safety.py.)
    for det in _unacknowledged(a2):
        assert c.post(f"/v1/activities/{a2}/safety/{det}/acknowledge").status_code == 200
    assert c.post(f"/v1/activities/{a2}/sign").status_code == 200

    with SessionLocal() as s:
        assert s.get(SessionRecording, uuid.UUID(rid)) is not None, \
            "P's kept recording was destroyed by a later sign — chain-scope bug"
        assert s.get(Activity, uuid.UUID(p_id)).ai_draft == \
            "draft text mentioning something worth remembering", \
            "P's kept ai_draft was destroyed by a later sign — chain-scope bug"
        assert s.get(MindmapNodeGrounding, grounding_id) is not None, \
            "P's kept mindmap quote was destroyed by a later sign — chain-scope bug"
