# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Purge must leave NO fragment of the source behind.

Residue traps this covers (spec §5), each proven real before it is fixed:
  A. `amend` copies `inputs=src.inputs`, so a chain holds one capture copy PER ROW. Purging
     one row while siblings keep a copy is a false delete.
  B. `safety_feedback` rows with kind='under_call' carry `detection_id = NULL` and a
     `span_text` that is a missed statement FROM THE SOURCE. They cascade only from
     `activity_id`, so deleting SafetyDetection rows does not reach them.
  C. a mindmap can be generated on a DRAFT (grounds on final_content or ai_draft). If the
     therapist later edits a passage OUT of the signed final_content, the quote already
     persisted in MindmapNodeGrounding/MindmapReinforcement would otherwise survive
     purge_therapist_source nulling ai_draft — a verbatim fragment of exactly the material
     she edited away.

Every test is non-vacuous: the row/value is proven to exist BEFORE the purge runs.
"""
import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import (
    Activity,
    MindmapNode,
    MindmapNodeGrounding,
    MindmapReinforcement,
    SafetyDetection,
    SafetyFeedback,
)
from app.retention import (
    chain_activity_ids,
    purge_mindmap_quotes_not_in_final_content,
    purge_orphan_source_feedback,
    purge_therapist_source,
)


def _client_and_draft(c, text="the therapist's own typed account"):
    cid = c.post("/v1/clients", json={"identifier": f"PUR-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    return cid, aid


def _sign(c, aid, *, final="Signed note body."):
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = final
        s.add(a)
        s.commit()
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200, r.text
    return r


def _captures(ids):
    with SessionLocal() as s:
        return [
            (s.get(Activity, i).inputs or {}).get("text") for i in ids
        ]


# --- chain walk (trap A) -----------------------------------------------------------------------

def test_chain_walks_a_two_deep_amendment_chain_from_any_member(migrated_db):
    c = make_authed_client(migrated_db)
    _, a1 = _client_and_draft(c)
    _sign(c, a1)
    a2 = c.post(f"/v1/activities/{a1}/amend").json()["id"]
    _sign(c, a2)
    a3 = c.post(f"/v1/activities/{a2}/amend").json()["id"]
    expected = {uuid.UUID(a1), uuid.UUID(a2), uuid.UUID(a3)}
    with SessionLocal() as s:
        for member in (a1, a2, a3):
            got = set(chain_activity_ids(s, s.get(Activity, uuid.UUID(member))))
            assert got == expected, f"walking from {member} missed part of the chain"


def test_chain_excludes_unrelated_notes_for_the_same_client(migrated_db):
    c = make_authed_client(migrated_db)
    cid, a1 = _client_and_draft(c)
    _sign(c, a1)
    a2 = c.post(f"/v1/activities/{a1}/amend").json()["id"]
    other = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "unrelated"},
    }).json()["id"]
    with SessionLocal() as s:
        got = set(chain_activity_ids(s, s.get(Activity, uuid.UUID(a1))))
    assert got == {uuid.UUID(a1), uuid.UUID(a2)}
    assert uuid.UUID(other) not in got


def test_chain_of_a_lone_note_is_just_itself(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        got = chain_activity_ids(s, s.get(Activity, uuid.UUID(aid)))
    assert got == [uuid.UUID(aid)]


def test_chain_skips_a_malformed_amends_id_without_crashing_other_notes(migrated_db):
    """A single corrupted provenance value must not break chain resolution (and therefore
    purge) for every other note this client has."""
    c = make_authed_client(migrated_db)
    cid, a1 = _client_and_draft(c)
    with SessionLocal() as s:
        bad = Activity(
            client_id=uuid.UUID(cid), type="session_note", format="PIRP",
            inputs={"text": "x"}, provenance={"amends_id": "not-a-uuid"},
        )
        s.add(bad)
        s.commit()
    with SessionLocal() as s:
        got = chain_activity_ids(s, s.get(Activity, uuid.UUID(a1)))
    assert got == [uuid.UUID(a1)]


# --- trap A: the capture is duplicated across the chain -----------------------------------------

def test_purge_removes_the_capture_from_every_row_in_the_chain(migrated_db):
    c = make_authed_client(migrated_db)
    _, a1 = _client_and_draft(c, text="she described a hard week at work")
    _sign(c, a1)
    a2 = c.post(f"/v1/activities/{a1}/amend").json()["id"]
    _sign(c, a2)
    a3 = c.post(f"/v1/activities/{a2}/amend").json()["id"]
    ids = [uuid.UUID(x) for x in (a1, a2, a3)]
    # NON-VACUOUS: amend copied the capture onto every row, so all three hold it now
    assert _captures(ids) == ["she described a hard week at work"] * 3
    with SessionLocal() as s:
        purge_therapist_source(s, ids, outcome="purged_at_sign")
        s.commit()
    assert _captures(ids) == [None, None, None]


def test_purge_preserves_other_inputs_keys(migrated_db):
    """Only the capture goes — inputs is not blanket-cleared."""
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"KEY-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "capture", "session_date": "2026-07-01"},
    }).json()["id"]
    with SessionLocal() as s:  # NON-VACUOUS: both keys present before the purge runs
        a = s.get(Activity, uuid.UUID(aid))
        assert a.inputs["text"] == "capture"
        assert a.inputs["session_date"] == "2026-07-01"
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
        a = s.get(Activity, uuid.UUID(aid))
        assert "text" not in (a.inputs or {})
        assert a.inputs["session_date"] == "2026-07-01"


def test_purge_nulls_ai_draft_and_drops_only_not_in_note_detections(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.ai_draft = "draft echoing the capture verbatim"
        a.final_content = "Signed note body."
        s.add(a)
        s.add(SafetyDetection(activity_id=uuid.UUID(aid), category="self_harm",
                              span_text="source-only excerpt", detected_by="lexicon", in_note=False))
        s.add(SafetyDetection(activity_id=uuid.UUID(aid), category="self_harm",
                              span_text="in-note excerpt", detected_by="lexicon", in_note=True))
        s.commit()
    with SessionLocal() as s:  # NON-VACUOUS
        rows = s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).all()
        assert {r.span_text for r in rows} == {"source-only excerpt", "in-note excerpt"}
        assert s.get(Activity, uuid.UUID(aid)).ai_draft is not None
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        rows = s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).all()
        # the in-note row is the note's OWN acknowledged safety record — it stays
        assert {r.span_text for r in rows} == {"in-note excerpt"}
        assert s.get(Activity, uuid.UUID(aid)).ai_draft is None


# --- trap B: under_call feedback carries verbatim source text -----------------------------------

def test_under_call_feedback_survives_a_detection_only_purge(migrated_db):
    """RED-first proof that trap B is real: deleting SafetyDetection rows does NOT reach an
    under_call row, because its detection_id is NULL and it cascades only from activity_id."""
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        s.add(SafetyDetection(activity_id=uuid.UUID(aid), category="self_harm",
                              span_text="an unrelated in-note excerpt", detected_by="lexicon", in_note=True))
        s.add(SafetyFeedback(activity_id=uuid.UUID(aid), kind="under_call", detection_id=None,
                             span_text="a missed statement from the source", category="self_harm"))
        s.commit()
    with SessionLocal() as s:  # NON-VACUOUS: prove the detection exists, then that the delete hit a real row
        assert s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).count() == 1
        deleted = s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).delete()
        assert deleted == 1, "the seeded SafetyDetection was never inserted — this test proves nothing"
        s.commit()
    with SessionLocal() as s:
        assert s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).count() == 0
        rows = s.query(SafetyFeedback).filter_by(activity_id=uuid.UUID(aid)).all()
        assert [r.span_text for r in rows] == ["a missed statement from the source"], (
            "trap B is not real on this schema — STOP and re-read spec §5 before changing anything"
        )


def test_purge_deletes_under_call_feedback_across_the_chain(migrated_db):
    c = make_authed_client(migrated_db)
    _, a1 = _client_and_draft(c)
    _sign(c, a1)
    a2 = c.post(f"/v1/activities/{a1}/amend").json()["id"]
    ids = [uuid.UUID(a1), uuid.UUID(a2)]
    with SessionLocal() as s:
        for i in ids:
            s.add(SafetyFeedback(activity_id=i, kind="under_call", detection_id=None,
                                 span_text="missed source statement", category="self_harm"))
        s.commit()
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.query(SafetyFeedback).filter(SafetyFeedback.activity_id.in_(ids)).count() == 2
    with SessionLocal() as s:
        purge_therapist_source(s, ids, outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        assert s.query(SafetyFeedback).filter(SafetyFeedback.activity_id.in_(ids)).count() == 0


def test_purge_keeps_over_call_feedback_attached_to_a_kept_in_note_detection(migrated_db):
    """An over_call row snapshots a detection. If its detection survives (in_note=True), so
    does it — purge must not over-reach into the note's own acknowledged safety record."""
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        det = SafetyDetection(activity_id=uuid.UUID(aid), category="self_harm",
                              span_text="in-note excerpt", detected_by="lexicon", in_note=True)
        s.add(det)
        s.flush()
        s.add(SafetyFeedback(activity_id=uuid.UUID(aid), kind="over_call", detection_id=det.id,
                             span_text="in-note excerpt", category="self_harm"))
        s.commit()
        det_id = det.id
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.get(SafetyDetection, det_id) is not None
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        # the row the feedback's cascade depends on must actually still be there
        assert s.get(SafetyDetection, det_id) is not None
        rows = s.query(SafetyFeedback).filter_by(activity_id=uuid.UUID(aid)).all()
        assert [r.kind for r in rows] == ["over_call"]


def test_orphan_feedback_purge_is_callable_on_its_own(migrated_db):
    """The transcript path reuses it without touching the therapist's capture."""
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c, text="keep me")
    with SessionLocal() as s:
        s.add(SafetyFeedback(activity_id=uuid.UUID(aid), kind="under_call", detection_id=None,
                             span_text="missed source statement", category="self_harm"))
        s.commit()
    with SessionLocal() as s:
        purge_orphan_source_feedback(s, [uuid.UUID(aid)])
        s.commit()
    with SessionLocal() as s:
        assert s.query(SafetyFeedback).filter_by(activity_id=uuid.UUID(aid)).count() == 0
        assert s.get(Activity, uuid.UUID(aid)).inputs["text"] == "keep me"


# --- empty-input and missing-inputs edge cases ---------------------------------------------------

def test_purge_therapist_source_on_empty_ids_is_a_no_op(migrated_db):
    with SessionLocal() as s:
        purge_therapist_source(s, [], outcome="purged_at_sign")  # must not raise
        s.commit()


def test_purge_orphan_source_feedback_on_empty_ids_is_a_no_op(migrated_db):
    with SessionLocal() as s:
        purge_orphan_source_feedback(s, [])  # must not raise
        s.commit()


def test_purge_mindmap_quotes_on_empty_ids_is_a_no_op(migrated_db):
    with SessionLocal() as s:
        purge_mindmap_quotes_not_in_final_content(s, [])  # must not raise
        s.commit()


def test_purge_therapist_source_handles_an_activity_with_no_inputs(migrated_db):
    """inputs is None (never captured, or a non-note activity type) must not crash the purge —
    there is nothing to strip."""
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": f"NOI-{uuid.uuid4().hex[:6]}"}).json()["id"]
    with SessionLocal() as s:
        a = Activity(client_id=uuid.UUID(cid), type="session_note", format="PIRP", inputs=None)
        s.add(a)
        s.commit()
        aid = a.id
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.get(Activity, aid).inputs is None
    with SessionLocal() as s:
        purge_therapist_source(s, [aid], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        assert s.get(Activity, aid).inputs is None
        assert s.get(Activity, aid).ai_draft is None


# --- trap C (fifth residue site): mindmap quotes that outlive an edited-out final_content --------

def test_purge_keeps_a_mindmap_quote_that_still_matches_final_content(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "She said work has been exhausting lately."
        s.add(a)
        s.commit()
        node = MindmapNode(client_id=a.client_id, source_activity_id=uuid.UUID(aid),
                            category="theme", ai_label="Work stress", state="unconfirmed")
        s.add(node)
        s.flush()
        s.add(MindmapNodeGrounding(node_id=node.id, source_activity_id=uuid.UUID(aid),
                                   quote="work has been exhausting", verification_stage="exact"))
        s.commit()
        node_id = node.id
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.query(MindmapNodeGrounding).filter_by(node_id=node_id).count() == 1
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        rows = s.query(MindmapNodeGrounding).filter_by(node_id=node_id).all()
        assert [r.quote for r in rows] == ["work has been exhausting"]
        assert s.get(MindmapNode, node_id) is not None


def test_purge_deletes_a_mindmap_quote_edited_out_of_final_content(migrated_db):
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "A calmer note that no longer mentions the earlier detail."
        s.add(a)
        s.commit()
        node = MindmapNode(client_id=a.client_id, source_activity_id=uuid.UUID(aid),
                            category="theme", ai_label="Something she cut", state="unconfirmed")
        s.add(node)
        s.flush()
        s.add(MindmapNodeGrounding(node_id=node.id, source_activity_id=uuid.UUID(aid),
                                   quote="a detail she later removed", verification_stage="exact"))
        s.commit()
        node_id = node.id
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.query(MindmapNodeGrounding).filter_by(node_id=node_id).count() == 1
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        assert s.query(MindmapNodeGrounding).filter_by(node_id=node_id).count() == 0
        # deleting the orphaned quote must not delete the node it was attached to
        assert s.get(MindmapNode, node_id) is not None


def test_purge_deletes_a_mindmap_quote_when_final_content_is_empty(migrated_db):
    """A draft-only mindmap (never signed) has no final_content — nothing can ground it, so
    every quote goes."""
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        node = MindmapNode(client_id=a.client_id, source_activity_id=uuid.UUID(aid),
                            category="theme", ai_label="Draft-only theme", state="unconfirmed")
        s.add(node)
        s.flush()
        s.add(MindmapNodeGrounding(node_id=node.id, source_activity_id=uuid.UUID(aid),
                                   quote="a quote from the unsigned draft", verification_stage="exact"))
        s.commit()
        node_id = node.id
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.query(MindmapNodeGrounding).filter_by(node_id=node_id).count() == 1
        assert s.get(Activity, uuid.UUID(aid)).final_content is None
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        assert s.query(MindmapNodeGrounding).filter_by(node_id=node_id).count() == 0
        assert s.get(MindmapNode, node_id) is not None


def test_purge_deletes_a_mindmap_reinforcement_quote_edited_out_of_final_content(migrated_db):
    """Reinforcement quotes are a second table grounded the same way — the surgical rule must
    reach both, and the target node it strengthens must survive."""
    c = make_authed_client(migrated_db)
    _, aid = _client_and_draft(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "A note that never repeats the earlier missed-work comment."
        s.add(a)
        s.commit()
        target = MindmapNode(client_id=a.client_id, source_activity_id=uuid.UUID(aid),
                              category="theme", ai_label="Work stress", state="confirmed")
        s.add(target)
        s.flush()
        s.add(MindmapReinforcement(
            target_node_id=target.id, source_activity_id=uuid.UUID(aid),
            quote="missed another day of work this week", verification_stage="exact",
            ai_reasoning="reinforces the existing work-stress theme", state="suggested",
        ))
        s.commit()
        target_id = target.id
    with SessionLocal() as s:  # NON-VACUOUS
        assert s.query(MindmapReinforcement).filter_by(target_node_id=target_id).count() == 1
    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()
    with SessionLocal() as s:
        assert s.query(MindmapReinforcement).filter_by(target_node_id=target_id).count() == 0
        assert s.get(MindmapNode, target_id) is not None
