# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The per-note source view and the per-session retention override.

The view is READ-ONLY: opening the panel must never write. Presence is the authority for what
is here; the stamp only ever explains why something is absent.
"""
import uuid

from authhelper import make_authed_client
from sqlalchemy import event

from app.db import SessionLocal
from app.models import (
    Activity,
    MindmapNode,
    MindmapNodeGrounding,
    SafetyDetection,
    SafetyFeedback,
    SessionRecording,
    TranscriptSegment,
)


def _draft(c, text="typed account"):
    cid = c.post("/v1/clients", json={"identifier": f"SRC-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    return cid, aid


def _sign(c, aid, final="Signed body."):
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = final
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200


def _record(c, cid, aid):
    """Grant consent and start a recording on `aid`, returning its id.

    The real endpoint is `POST /v1/activities/{id}/recording`, with consent a separate,
    standing per-client record — matches `tests/test_retention_stamp.py::_record`.
    """
    assert c.post(f"/v1/clients/{cid}/consent", json={"method": "verbal"}).status_code == 201
    return c.post(f"/v1/activities/{aid}/recording", json={"mime_type": "audio/webm"}).json()["id"]


def test_source_view_reports_a_kept_capture_with_its_text(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, aid = _draft(c, text="what I typed about the session")
    _sign(c, aid)
    v = c.get(f"/v1/activities/{aid}/source").json()
    assert v["therapist_source"]["present"] is True
    assert v["therapist_source"]["outcome"] == "kept"
    assert v["therapist_source"]["text"] == "what I typed about the session"
    assert v["therapist_source"]["scope"] == "chain"
    assert v["transcript"]["scope"] == "activity"


def test_source_view_reports_a_purged_capture_with_no_text_and_a_date(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    _, aid = _draft(c, text="what I typed")
    _sign(c, aid)
    side = c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]
    assert side["present"] is False
    assert side["outcome"] == "purged_at_sign"
    assert side["at"] is not None
    assert side["text"] is None, "a purged source must never be served back"


def test_source_view_returns_a_null_outcome_for_a_note_signed_before_the_stamp(migrated_db):
    """No backfill by inference: an unstamped note gets a null outcome, and the panel renders
    an explicit no-record state rather than guessing which thing happened."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c, text="kept text")
    _sign(c, aid)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        prov = dict(a.provenance or {})
        prov.pop("retention", None)
        a.provenance = prov
        a.inputs = {k: v for k, v in (a.inputs or {}).items() if k != "text"}
        s.add(a)
        s.commit()
    side = c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]
    assert side["present"] is False
    assert side["outcome"] is None


def test_source_view_reports_the_per_session_override_distinct_from_none(migrated_db):
    """The per-session override each side reports must let a client tell an explicit False
    (delete) apart from None (inherit) — conflating them would silently turn "use my default"
    into "delete" (task 9 gap: `PUT .../retention` writes this, but nothing previously read it
    back for a component to set a radio's initial state)."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)

    # No override set yet — both sides inherit.
    v = c.get(f"/v1/activities/{aid}/source").json()
    assert v["therapist_source"]["override"] is None
    assert v["transcript"]["override"] is None

    assert c.put(f"/v1/activities/{aid}/retention", json={"retain_therapist_source": False}).status_code == 200
    v = c.get(f"/v1/activities/{aid}/source").json()
    assert v["therapist_source"]["override"] is False

    assert c.put(f"/v1/activities/{aid}/retention", json={"retain_therapist_source": True}).status_code == 200
    v = c.get(f"/v1/activities/{aid}/source").json()
    assert v["therapist_source"]["override"] is True

    # Explicit null again (inherit) — must come back as genuine None, not accidentally
    # coerced to False by anything downstream.
    assert c.put(f"/v1/activities/{aid}/retention", json={"retain_therapist_source": None}).status_code == 200
    v = c.get(f"/v1/activities/{aid}/source").json()
    assert v["therapist_source"]["override"] is None


def test_source_view_reports_chain_position(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    _sign(c, aid)
    second = c.post(f"/v1/activities/{aid}/amend").json()["id"]
    _sign(c, second, final="Amended body.")
    third = c.post(f"/v1/activities/{second}/amend").json()["id"]

    assert c.get(f"/v1/activities/{aid}/source").json()["chain"] == {"position": 1, "length": 3}
    assert c.get(f"/v1/activities/{third}/source").json()["chain"] == {"position": 3, "length": 3}


def test_source_view_names_which_versions_hold_a_recording(migrated_db):
    """The recording binds to one version. An amendment must be able to say 'version 1 holds
    it and nothing you do here affects it' rather than a bare 'never existed'."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _record(c, cid, aid)
    with SessionLocal() as s:
        rec = s.get(SessionRecording, uuid.UUID(rid))
        rec.status = "ready_for_review"
        s.add(rec)
        s.add(TranscriptSegment(
            recording_id=rec.id, seq=0, start_ms=0, end_ms=1500, text="client said something",
        ))
        s.commit()
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 200
    assert c.put("/v1/retention", json={"retain_transcript": True}).status_code == 200
    _sign(c, aid)
    amended = c.post(f"/v1/activities/{aid}/amend").json()["id"]

    parent = c.get(f"/v1/activities/{aid}/source").json()["transcript"]
    assert parent["present"] is True
    assert parent["segments"] == [{"text": "client said something", "corrected": False}]
    assert parent["held_by_versions"] == [1]

    child = c.get(f"/v1/activities/{amended}/source").json()["transcript"]
    assert child["present"] is False
    assert child["held_by_versions"] == [1]


def test_source_view_marks_clinician_corrected_segments(migrated_db):
    """The review screen distinguishes the ASR's words from hers; the retained record must too.
    A transcript that silently blends machine output with human correction misattributes the
    CLIENT's verbatim words, which is the blur this product exists to prevent."""
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _record(c, cid, aid)
    with SessionLocal() as s:
        rec = s.get(SessionRecording, uuid.UUID(rid))
        rec.status = "ready_for_review"
        s.add(rec)
        s.add(TranscriptSegment(
            recording_id=rec.id, seq=0, start_ms=0, end_ms=1500,
            text="I felt much calmer this weke",
        ))
        s.add(TranscriptSegment(
            recording_id=rec.id, seq=1, start_ms=1500, end_ms=3000,
            text="and I slept better",
        ))
        s.commit()
        seg_id = str(
            s.query(TranscriptSegment)
            .filter_by(recording_id=rec.id, seq=0)
            .one()
            .id
        )
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 200
    assert c.put("/v1/retention", json={"retain_transcript": True}).status_code == 200

    # Stamp the correction through the real endpoint — this is the same flag the review screen
    # renders as "corrected by you", so it must be the one that survives into the retained view.
    patched = c.patch(f"/v1/segments/{seg_id}", json={"text": "I felt much calmer this week"})
    assert patched.status_code == 200

    _sign(c, aid)
    side = c.get(f"/v1/activities/{aid}/source").json()["transcript"]
    assert side["segments"] == [
        {"text": "I felt much calmer this week", "corrected": True},
        {"text": "and I slept better", "corrected": False},
    ]


def test_source_view_never_writes(migrated_db):
    """Opening the panel must not stage ANY object for persistence — not just leave the four
    Activity columns a before/after value comparison would think to check unchanged.

    Hooks `before_flush` on the `SessionLocal` sessionmaker (SQLAlchemy session events attach
    session-wide, so this fires for the request's own session even though the test never sees
    that session object) and records every instance in `session.new | session.dirty |
    session.deleted` at flush time — on ANY table, not just Activity.

    A before/after value comparison is the weaker proof it replaces, and fails to catch two
    real regressions: a write to some OTHER table (nothing to compare against), and — less
    obviously — a write to Activity itself that a scan-level engine hook would ALSO miss:
    reassigning `activity.provenance` to a dict that happens to be byte-identical to what's
    already loaded marks the instance dirty (`session.dirty`) but SQLAlchemy's flush then finds
    no attribute history differs and emits no SQL at all — so neither a resulting-value
    comparison NOR a captured-SQL-statement list would ever see it. Session-level dirty
    tracking is the one signal that fires before that optimization discards the write, which is
    why this hooks `before_flush` rather than `before_cursor_execute`."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    _sign(c, aid)

    touched: list[str] = []

    def _record(session, flush_context, instances):
        touched.extend(type(obj).__name__ for obj in (*session.new, *session.dirty, *session.deleted))

    event.listen(SessionLocal, "before_flush", _record)
    try:
        r = c.get(f"/v1/activities/{aid}/source")
    finally:
        event.remove(SessionLocal, "before_flush", _record)

    assert r.status_code == 200
    assert touched == [], f"GET .../source staged object(s) for a flush: {touched}"


def test_source_view_is_owner_scoped(migrated_db):
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    _, aid = _draft(a_client)
    _sign(a_client, aid)
    assert b_client.get(f"/v1/activities/{aid}/source").status_code == 404


def test_per_session_override_writes_the_activity_level(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    r = c.put(f"/v1/activities/{aid}/retention", json={"retain_therapist_source": False})
    assert r.status_code == 200
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).retain_therapist_source is False


def test_per_session_override_distinguishes_explicit_null_from_omitted(migrated_db):
    """Explicit null means inherit; omitting a field leaves it alone. Conflating them would
    silently reset the other source's override."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    c.put(f"/v1/activities/{aid}/retention",
          json={"retain_therapist_source": False, "retain_transcript": True})
    c.put(f"/v1/activities/{aid}/retention", json={"retain_therapist_source": None})
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.retain_therapist_source is None
        assert a.retain_transcript is True


def test_per_session_override_is_owner_scoped(migrated_db):
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    _, aid = _draft(a_client)
    assert b_client.put(f"/v1/activities/{aid}/retention",
                        json={"retain_transcript": True}).status_code == 404


def _seed_residue(aid, *, final="Signed body."):
    """Create a NON-ZERO row at every residue site (spec §5) plus one row that must SURVIVE.

    A test that deletes zero rows proves nothing — slice 1 reported a trap 'confirmed' for
    days on a RED test that created no rows to delete.
    """
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = final
        a.ai_draft = "draft text including a passage she edited out"
        s.add(a)
        s.add(SafetyDetection(activity_id=a.id, category="self_harm",
                              span_text="verbatim from the source", detected_by="lexicon",
                              in_note=False, acknowledged=True))
        s.add(SafetyDetection(activity_id=a.id, category="self_harm",
                              span_text="Signed body.", detected_by="lexicon",
                              in_note=True, acknowledged=True))
        s.add(SafetyFeedback(activity_id=a.id, kind="under_call",
                             span_text="a statement she flagged as missed"))
        node = MindmapNode(client_id=a.client_id, category="pattern", ai_label="a label",
                           state="confirmed", origin="ai")
        s.add(node)
        s.flush()
        s.add(MindmapNodeGrounding(node_id=node.id, source_activity_id=a.id,
                                   quote="a passage she edited out",
                                   verification_stage="exact"))
        s.add(MindmapNodeGrounding(node_id=node.id, source_activity_id=a.id,
                                   quote="Signed body.", verification_stage="exact"))
        s.commit()
        return node.id


def _residue_counts(aid):
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        return {
            "text": (a.inputs or {}).get("text"),
            "ai_draft": a.ai_draft,
            "det_not_in_note": s.query(SafetyDetection).filter_by(
                activity_id=a.id, in_note=False).count(),
            "det_in_note": s.query(SafetyDetection).filter_by(
                activity_id=a.id, in_note=True).count(),
            "under_call": s.query(SafetyFeedback).filter_by(
                activity_id=a.id, kind="under_call").count(),
            "quotes": [g.quote for g in s.query(MindmapNodeGrounding).filter_by(
                source_activity_id=a.id).all()],
        }


def test_delete_therapist_source_clears_every_residue_site(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, aid = _draft(c, text="what I typed")
    _seed_residue(aid)
    _sign(c, aid)

    before = _residue_counts(aid)
    assert before["text"] == "what I typed"
    assert before["ai_draft"] is not None
    assert before["det_not_in_note"] == 1
    assert before["under_call"] == 1
    assert sorted(before["quotes"]) == ["Signed body.", "a passage she edited out"]

    assert c.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 204

    after = _residue_counts(aid)
    assert after["text"] is None
    assert after["ai_draft"] is None
    assert after["det_not_in_note"] == 0
    assert after["under_call"] == 0
    assert after["quotes"] == ["Signed body."], "a quote still in the signed note is her work"
    assert after["det_in_note"] == 1, "the note's own acknowledged safety record survives"


def test_delete_therapist_source_stamps_deleted_on_demand_with_a_date(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _draft(c, text="what I typed")
    _sign(c, aid)
    c.delete(f"/v1/activities/{aid}/source/therapist_source")
    side = c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]
    assert side["outcome"] == "deleted_on_demand"
    assert side["at"] is not None


def test_delete_therapist_source_spans_the_whole_amendment_chain(migrated_db):
    """amend copies inputs onto every row (trap A). Deleting one row while siblings keep a
    copy is a false delete."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, first = _draft(c, text="the original capture")
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]
    _sign(c, second, final="Amended body.")
    third = c.post(f"/v1/activities/{second}/amend").json()["id"]
    _sign(c, third, final="Amended twice.")

    for aid in (first, second, third):
        assert c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["present"] is True

    assert c.delete(f"/v1/activities/{third}/source/therapist_source").status_code == 204

    for aid in (first, second, third):
        side = c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]
        assert side["present"] is False, f"{aid} kept a copy — a false delete"
        assert side["outcome"] == "deleted_on_demand"


def test_delete_transcript_on_an_amendment_leaves_the_parents_recording_intact(migrated_db):
    """The opposite scope, deliberately: a recording binds to the version that made it, and
    chain-scoping this purge would destroy a recording she chose to keep at an earlier sign."""
    c = make_authed_client(migrated_db)
    cid, first = _draft(c)
    rid = _record(c, cid, first)
    with SessionLocal() as s:
        rec = s.get(SessionRecording, uuid.UUID(rid))
        rec.status = "ready_for_review"
        s.add(rec)
        s.add(TranscriptSegment(recording_id=rec.id, seq=0, start_ms=0, end_ms=1500,
                                text="client said something"))
        s.commit()
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 200
    assert c.put("/v1/retention", json={"retain_transcript": True}).status_code == 200
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]
    _sign(c, second, final="Amended body.")

    assert c.delete(f"/v1/activities/{second}/source/transcript").status_code == 409

    parent = c.get(f"/v1/activities/{first}/source").json()["transcript"]
    assert parent["present"] is True
    assert parent["segments"] == [{"text": "client said something", "corrected": False}]


def test_delete_transcript_removes_the_recording_and_stamps_it(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid = _draft(c)
    rid = _record(c, cid, aid)
    with SessionLocal() as s:
        rec = s.get(SessionRecording, uuid.UUID(rid))
        rec.status = "ready_for_review"
        s.add(rec)
        s.add(TranscriptSegment(recording_id=rec.id, seq=0, start_ms=0, end_ms=1500,
                                text="client said something"))
        s.commit()
    assert c.post(f"/v1/recordings/{rid}/approve").status_code == 200
    assert c.put("/v1/retention", json={"retain_transcript": True}).status_code == 200
    _sign(c, aid)

    assert c.delete(f"/v1/activities/{aid}/source/transcript").status_code == 204
    side = c.get(f"/v1/activities/{aid}/source").json()["transcript"]
    assert side["present"] is False
    assert side["outcome"] == "deleted_on_demand"
    with SessionLocal() as s:
        assert s.get(SessionRecording, uuid.UUID(rid)) is None
        # `side["segments"] == []` alone is vacuous — source_view returns [] for ANY activity
        # with no recording row, whether or not the segments were actually deleted (Finding 4,
        # 2026-07-28 review). Query the table directly to prove the rows are really gone.
        assert s.query(TranscriptSegment).filter_by(recording_id=uuid.UUID(rid)).count() == 0


def test_delete_refuses_a_draft_transcript(migrated_db):
    """2026-08-01 scope decision: "My own notes" became deletable from a draft (see
    test_draft_source_delete.py) but the transcript did not — it has its own pre-approval
    escape hatch (`discard_recording`), and destroying an approved transcript mid-draft is a
    separate question. Deleting the whole draft already exists.

    Fix wave, Minor 4 (2026-08-02): asserting only the status code was mutation-weak — this
    draft has no recording either, so deleting the `a.status == "draft"` guard in
    `delete_source` still 409s (falls through to "this note holds no recording"), and the test
    kept passing with the guard gone. Assert the detail string too, so it actually pins down
    which guard fired."""
    c = make_authed_client(migrated_db)
    _, aid = _draft(c, text="still working on this")
    r = c.delete(f"/v1/activities/{aid}/source/transcript")
    assert r.status_code == 409
    assert r.json()["detail"] == "a draft's source is still in use — delete the draft instead"


def test_delete_refuses_an_unknown_kind(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _draft(c)
    _sign(c, aid)
    assert c.delete(f"/v1/activities/{aid}/source/everything").status_code == 422


def test_delete_is_owner_scoped(migrated_db):
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    _, aid = _draft(a_client, text="mine")
    _sign(a_client, aid)
    assert b_client.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 404
    assert a_client.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["present"] is True


def test_delete_therapist_source_clears_model_audit_on_an_open_chain_sibling(migrated_db):
    """Reviewer Finding 1 (2026-07-28): purge_therapist_source must null model_audit on every
    chain row it touches, not just inputs/ai_draft. sign() never needed this — it uncondition-
    ally nulls model_audit on the only activity it signs, the sole draft in ITS chain. This
    route can be invoked from a SIGNED sibling while a draft amendment is still open, and that
    open draft's model_audit can embed the capture verbatim in its stored generation prompt
    (`ORIGINAL SESSION CONTENT:` in synthesis_prompt) — served back in full by
    GET .../audit for any draft, regardless of which activity the delete targeted.

    `model_audit` is seeded directly on the draft, exactly as `_seed_residue` seeds every other
    residue site, rather than by driving a real POST .../generate call through the mocked
    gateway: seeding keeps this test about Finding 1 alone, with no streaming/gateway machinery
    between the setup and the assertion. (The wholesale-provenance defect that once made driving
    the real call impossible — generate() replacing `activity.provenance` instead of spreading
    it, dropping `amends_id` and silently removing an amendment from `chain_activity_ids` and
    therefore from every chain-scoped purge — was fixed in this same branch; `generate()` now
    spreads the existing provenance, see app/activities.py.)
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, first = _draft(c, text="the original capture she typed")
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]  # still a draft

    with SessionLocal() as s:
        row = s.get(Activity, uuid.UUID(second))
        row.model_audit = [{
            "label": "synthesis", "egress": False, "provider": "local", "tier": 1,
            "sent": "SYSTEM...\n\nORIGINAL SESSION CONTENT:\nthe original capture she typed",
            "response": "a generated draft", "raw_response": None, "substitutions": [],
            "entities_redacted": 0,
        }]
        s.add(row)
        s.commit()

    before = c.get(f"/v1/activities/{second}/audit").json()
    assert before["status"] == "available", "setup must actually produce an audit trail"
    assert "the original capture she typed" in before["calls"][0]["sent"], (
        "setup must actually embed the capture verbatim, or this proves nothing"
    )

    assert c.delete(f"/v1/activities/{first}/source/therapist_source").status_code == 204

    audit = c.get(f"/v1/activities/{second}/audit").json()
    # Fix wave, Important 1 (2026-08-02): `second` is itself a draft — it has never been
    # signed — so "cleared" (which the UI renders as "...cleared when this note was signed")
    # would name an event that never happened to THIS row. `get_audit` reports "unavailable"
    # for any draft with no stored audit, whatever nulled it. The load-bearing fact Finding 1
    # protects is unchanged: `calls` is empty, so the capture never comes back through this
    # sibling's audit trail.
    assert audit == {"status": "unavailable", "calls": []}, (
        "the open draft amendment's audit trail still serves the capture "
        "she was told was deleted"
    )


def test_an_amendment_created_after_a_delete_does_not_erase_the_deletion(migrated_db):
    """Reviewer Critical 2 (2026-07-29): the order the earlier test does NOT cover — delete
    FIRST, amend AFTER. `amend` copies `inputs` but built a FRESH provenance dict, so the new
    row carried no stamp; at its own sign `therapist_text_present` was False with no prior
    stamp, and `never_existed` won. Version 2 then rendered "Nothing was typed or dictated for
    this note" while version 1 said "You deleted this on <date>": two versions of one note
    giving contradictory histories of the same material, with the false one erasing a
    destruction she performed.
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, first = _draft(c, text="the original capture")
    _sign(c, first)
    assert c.get(f"/v1/activities/{first}/source").json()["therapist_source"]["present"] is True

    assert c.delete(f"/v1/activities/{first}/source/therapist_source").status_code == 204
    deleted = c.get(f"/v1/activities/{first}/source").json()["therapist_source"]
    assert deleted["outcome"] == "deleted_on_demand", "setup must actually record the deletion"
    deleted_at = deleted["at"]
    assert deleted_at is not None

    second = c.post(f"/v1/activities/{first}/amend").json()["id"]
    _sign(c, second, final="Amended body.")

    after = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert after["outcome"] == "deleted_on_demand", (
        "the amendment claims the capture never existed, erasing a deletion she performed"
    )
    assert after["at"] == deleted_at, "the amendment must name the real deletion's date"
    # ...and the two versions must not contradict each other.
    assert c.get(f"/v1/activities/{first}/source").json()["therapist_source"] == deleted


def test_an_amendment_of_a_note_purged_at_sign_does_not_claim_it_never_existed(migrated_db):
    """The same shape via the other destruction outcome (reviewer Critical 2): retain=False,
    sign, amend, sign. Version 2 must name the purge that really happened, and version 1's date
    must not slide forward to the amendment's sign — the vacuous purge at that second sign
    destroyed nothing.
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    _, first = _draft(c, text="the original capture")
    _sign(c, first)
    purged = c.get(f"/v1/activities/{first}/source").json()["therapist_source"]
    assert purged["outcome"] == "purged_at_sign", "setup must actually purge at sign"
    purged_at = purged["at"]
    assert purged_at is not None

    second = c.post(f"/v1/activities/{first}/amend").json()["id"]
    _sign(c, second, final="Amended body.")

    after = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert after["outcome"] == "purged_at_sign", (
        "the amendment claims the capture never existed, erasing the purge she chose"
    )
    assert after["at"] == purged_at
    assert c.get(f"/v1/activities/{first}/source").json()["therapist_source"]["at"] == purged_at, (
        "signing the amendment moved the first version's deletion date forward"
    )


def test_signing_an_amendment_does_not_invent_a_deletion_on_the_parent(migrated_db):
    """Reviewer R2 (2026-07-30): a note with no typed capture at all — the shape of every ambient
    recorded session — signed under retain=false, then amended and signed again. The second sign
    fires a chain-wide purge over rows that hold nothing, and the chain-wide stamp wrote
    `purged_at_sign` (today) onto version 1, whose true record was `never_existed`. Version 1 then
    claimed a destruction that never happened while version 2 said nothing was ever there: two
    versions of one note contradicting each other again, with the false one INVENTING a deletion.
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    _, first = _draft(c, text="")
    _sign(c, first)
    before = c.get(f"/v1/activities/{first}/source").json()["therapist_source"]
    assert before["outcome"] == "never_existed", "setup: nothing was ever typed on this note"
    assert before["at"] is None

    second = c.post(f"/v1/activities/{first}/amend").json()["id"]
    _sign(c, second, final="Amended body.")

    after = c.get(f"/v1/activities/{first}/source").json()["therapist_source"]
    assert after["outcome"] == "never_existed", (
        "signing the amendment invented a destruction on version 1"
    )
    assert after["at"] is None, "a note that never held a capture must carry no deletion date"
    assert c.get(f"/v1/activities/{second}/source").json()["therapist_source"]["outcome"] == (
        "never_existed"
    ), "the two versions must not name the same material's fate differently"


def test_delete_therapist_source_outcome_survives_the_open_siblings_own_sign(migrated_db):
    """Reviewer Finding 2 (2026-07-28): a chain-wide delete stamps `deleted_on_demand` on an
    in-chain DRAFT amendment too (purge_therapist_source empties its inputs["text"] along with
    the signed row it was invoked on). When that draft is later signed, record_sign_outcomes
    must not see the purge's own emptied text and conclude the material 'never_existed' —
    that would erase the true deleted_on_demand record into a false one, leaving one version's
    panel naming the same material's fate two different ways."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, first = _draft(c, text="the original capture")
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]  # still a draft

    assert c.delete(f"/v1/activities/{first}/source/therapist_source").status_code == 204
    before = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert before["outcome"] == "deleted_on_demand", "setup must actually reach the open sibling"
    original_at = before["at"]
    assert original_at is not None

    _sign(c, second, final="Amended body.")

    after = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert after["outcome"] == "deleted_on_demand", "its own sign erased a true deletion record"
    assert after["at"] == original_at, "the original deletion date must survive, not be restamped"
