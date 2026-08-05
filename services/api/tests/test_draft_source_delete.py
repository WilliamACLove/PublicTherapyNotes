# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Deleting "My own notes" from a DRAFT, with the same receipt a signed note gets.

Until 2026-08-01 the only way to destroy a draft's capture was to destroy the whole draft, and an
accidental back door (`PUT` replacing `inputs` wholesale) did it with no record at all. This is the
deliberate path: the same route, the same purge, the same `deleted_on_demand` stamp — differing in
exactly one respect, that the note she is drafting survives.
"""
import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import Activity
from app.retention import purge_therapist_source, retention_stamp


def _client(c):
    return c.post("/v1/clients", json={"identifier": f"DSD-{uuid.uuid4().hex[:6]}"}).json()["id"]


def _draft(c, cid, *, text="she described the argument with her sister", ai_draft=None,
           final_content=None):
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    if ai_draft is not None or final_content is not None:
        with SessionLocal() as s:
            a = s.get(Activity, uuid.UUID(aid))
            a.ai_draft = ai_draft
            a.final_content = final_content
            s.add(a)
            s.commit()
    return aid


def test_keep_draft_notes_preserves_the_working_note(migrated_db):
    """On a row with no final_content, `ai_draft` IS the note she is writing — not residue."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="The drafted note body.")

    with SessionLocal() as s:
        purge_therapist_source(
            s, [uuid.UUID(aid)], outcome="deleted_on_demand", keep_draft_notes=True
        )
        s.commit()

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.ai_draft == "The drafted note body.", "the working note was destroyed"
        assert "text" not in (a.inputs or {}), "the capture must still be gone"
        assert retention_stamp(a, "therapist_source")["outcome"] == "deleted_on_demand"


def test_keep_draft_notes_still_clears_residue_where_final_content_exists(migrated_db):
    """`final_content` present means `ai_draft` is a superseded pre-edit copy — still residue,
    still derived from the capture, still destroyed."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="pre-edit body", final_content="her edited body")

    with SessionLocal() as s:
        purge_therapist_source(
            s, [uuid.UUID(aid)], outcome="deleted_on_demand", keep_draft_notes=True
        )
        s.commit()

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.ai_draft is None
        assert a.final_content == "her edited body", "the clinical record is never destroyed"


def test_the_flag_acts_per_row_across_a_mixed_chain(migrated_db):
    """The purge is chain-wide, and a chain routinely holds both: a signed parent (where
    `ai_draft` is residue) and an open draft amendment (where it is the note). One call, two
    different correct answers — a flag applied to the whole call rather than per row would
    either destroy her working note or leave residue on a signed row."""
    c = make_authed_client(migrated_db)
    cid = _client(c)
    signed = _draft(c, cid, ai_draft="parent residue", final_content="Signed body.")
    draft = _draft(c, cid, ai_draft="the note being written")

    with SessionLocal() as s:
        purge_therapist_source(
            s, [uuid.UUID(signed), uuid.UUID(draft)],
            outcome="deleted_on_demand", keep_draft_notes=True,
        )
        s.commit()

    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(signed)).ai_draft is None, "residue survived on a signed row"
        assert s.get(Activity, uuid.UUID(draft)).ai_draft == "the note being written"
        # Both rows really held text, so both carry their own receipt.
        for aid in (signed, draft):
            stamp = retention_stamp(s.get(Activity, uuid.UUID(aid)), "therapist_source")
            assert stamp["outcome"] == "deleted_on_demand"


def test_the_default_is_byte_identical_to_today(migrated_db):
    """Every existing caller (sign, per-note delete, bulk delete) omits the flag and must not
    move. This is the regression pin for the whole task."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="The drafted note body.")

    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()

    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft is None


def test_a_grounding_verbatim_in_the_surviving_draft_note_survives(migrated_db):
    """With the working note kept, its quotes are still verifiable against it. Purging them
    would destroy curated mindmap work over a deleted capture — a delete reaching further than
    it says it does."""
    from app.models import MindmapNode, MindmapNodeGrounding

    c = make_authed_client(migrated_db)
    cid = _client(c)
    aid = _draft(c, cid, ai_draft="She named the fear of being a burden.")

    with SessionLocal() as s:
        node = MindmapNode(client_id=uuid.UUID(cid), source_activity_id=uuid.UUID(aid),
                           category="theme", ai_label="Burden")
        s.add(node)
        s.commit()
        kept = MindmapNodeGrounding(node_id=node.id, source_activity_id=uuid.UUID(aid),
                                    quote="the fear of being a burden",
                                    verification_stage="exact")
        cut = MindmapNodeGrounding(node_id=node.id, source_activity_id=uuid.UUID(aid),
                                   quote="a sentence that is nowhere in the note",
                                   verification_stage="exact")
        s.add_all([kept, cut])
        s.commit()
        kept_id, cut_id = kept.id, cut.id

    with SessionLocal() as s:
        purge_therapist_source(
            s, [uuid.UUID(aid)], outcome="deleted_on_demand", keep_draft_notes=True
        )
        s.commit()

    with SessionLocal() as s:
        assert s.get(MindmapNodeGrounding, kept_id) is not None, \
            "a quote still verbatim in the surviving note was destroyed"
        assert s.get(MindmapNodeGrounding, cut_id) is None, \
            "a quote grounded in nothing must still go"


def test_the_signed_path_still_purges_every_grounding(migrated_db):
    """Regression pin for the containment change. Without keep_draft_notes, ai_draft is nulled
    before the containment test runs, so a draft row grounds nothing and all its quotes go —
    exactly as before."""
    from app.models import MindmapNode, MindmapNodeGrounding

    c = make_authed_client(migrated_db)
    cid = _client(c)
    aid = _draft(c, cid, ai_draft="She named the fear of being a burden.")

    with SessionLocal() as s:
        node = MindmapNode(client_id=uuid.UUID(cid), source_activity_id=uuid.UUID(aid),
                           category="theme", ai_label="Burden")
        s.add(node)
        s.commit()
        g = MindmapNodeGrounding(node_id=node.id, source_activity_id=uuid.UUID(aid),
                                 quote="the fear of being a burden",
                                 verification_stage="exact")
        s.add(g)
        s.commit()
        gid = g.id

    with SessionLocal() as s:
        purge_therapist_source(s, [uuid.UUID(aid)], outcome="purged_at_sign")
        s.commit()

    with SessionLocal() as s:
        assert s.get(MindmapNodeGrounding, gid) is None


def test_deleting_my_own_notes_on_a_draft_leaves_a_receipt(migrated_db):
    """The headline. Same route, same stamp the signed path writes."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="The drafted note body.")

    r = c.delete(f"/v1/activities/{aid}/source/therapist_source")
    assert r.status_code == 204, r.text

    view = c.get(f"/v1/activities/{aid}/source").json()
    assert view["therapist_source"]["present"] is False
    assert view["therapist_source"]["outcome"] == "deleted_on_demand"
    assert view["therapist_source"]["at"] is not None, "a destruction carries its date"

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.ai_draft == "The drafted note body.", "the note she is drafting survives"
        assert a.model_audit is None, "the audit embeds the capture verbatim and must go"


def test_after_the_delete_the_audit_endpoint_says_unavailable_not_cleared(migrated_db):
    """Fix wave, Important 1 (2026-08-02). `model_audit` goes with the capture it embeds
    (previous test), but this draft has never been signed — `GET .../audit` must not tell her
    it "was cleared when this note was signed", which names an event that hasn't happened."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="The drafted note body.")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.model_audit = [{
            "label": "synthesis", "egress": False, "provider": "local", "tier": 1,
            "sent": "x", "response": "y",
        }]
        s.commit()

    assert c.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 204

    r = c.get(f"/v1/activities/{aid}/audit")
    assert r.json() == {"status": "unavailable", "calls": []}


def test_source_excerpts_go_but_the_notes_own_safety_record_stays(migrated_db):
    """`in_note=False` detections are verbatim SOURCE excerpts — leaving them would keep serving
    fragments of material the receipt says is gone. `in_note=True` detections are text that is IN
    the note she is writing: her own clinical record, never destroyed by a source delete."""
    from app.models import SafetyDetection

    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="Client reported hopelessness.")
    with SessionLocal() as s:
        s.add_all([
            SafetyDetection(activity_id=uuid.UUID(aid), category="suicidal_ideation",
                            span_text="a verbatim excerpt from the capture",
                            detected_by="lexicon", in_note=False),
            SafetyDetection(activity_id=uuid.UUID(aid), category="suicidal_ideation",
                            span_text="Client reported hopelessness.",
                            detected_by="lexicon", in_note=True),
        ])
        s.commit()

    assert c.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 204

    with SessionLocal() as s:
        rows = s.query(SafetyDetection).filter_by(activity_id=uuid.UUID(aid)).all()
        assert [r.in_note for r in rows] == [True], "the wrong detections survived"


def test_a_second_delete_on_the_same_draft_is_refused(migrated_db):
    """The existing "nothing to delete" guard now covers this case too — a delete that destroys
    nothing must not write a second, later-dated receipt over the true one."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c))
    assert c.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 204
    first = c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["at"]

    again = c.delete(f"/v1/activities/{aid}/source/therapist_source")
    assert again.status_code == 409
    assert again.json()["detail"] == "nothing to delete"
    assert c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["at"] == first


def test_a_transcript_on_a_draft_is_still_refused(migrated_db):
    """Scope decision, 2026-08-01: only "My own notes" becomes deletable on a draft."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c))

    r = c.delete(f"/v1/activities/{aid}/source/transcript")
    assert r.status_code == 409
    assert r.json()["detail"] == "a draft's source is still in use — delete the draft instead"


def test_signing_after_the_delete_keeps_the_true_record(migrated_db):
    """`record_sign_outcomes` must not overwrite `deleted_on_demand` with `never_existed`
    just because the purge already emptied the row. The whole feature rests on this."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, _client(c), ai_draft="The drafted note body.")
    assert c.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 204

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed note body."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200

    view = c.get(f"/v1/activities/{aid}/source").json()
    assert view["therapist_source"]["outcome"] == "deleted_on_demand", \
        "signing rewrote a real deletion as if it had never existed"


def test_another_users_draft_is_not_reachable(migrated_db):
    """The route is owner-scoped; the new draft branch must not have opened a hole."""
    owner = make_authed_client(migrated_db)
    aid = _draft(owner, _client(owner))
    intruder = make_authed_client(migrated_db)

    assert intruder.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 404
    with SessionLocal() as s:
        assert "text" in (s.get(Activity, uuid.UUID(aid)).inputs or {})
