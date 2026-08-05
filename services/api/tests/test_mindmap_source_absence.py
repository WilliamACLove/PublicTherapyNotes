# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Why a mindmap node's grounding quote is gone.

Slice 1's floor said "deleted when you signed" for ANY empty quote. Once a quote can be purged
months after signing, that sentence is false — so the server must say SOMETHING happened, or say
it does not know. It deliberately stops there: a node's groundings can span sessions via
reinforcement-confirm, so once every quote is purged there is no record of which session's purge
removed the LAST one, and naming a specific act or date would be a claim the data cannot support
(see app.retention.source_absence for the full rationale). The precise act and date remain on the
note's own Source material panel, tested separately in test_source_endpoints.py.
"""
import uuid
from datetime import UTC, datetime

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import Activity, MindmapNode, MindmapNodeGrounding, MindmapReinforcement
from app.retention import source_absence, stamp_retention


def _note_with_node(c, *, quote, text="typed capture"):
    cid = c.post("/v1/clients", json={"identifier": f"ABS-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed body."
        s.add(a)
        # `source_activity_id` is set on the node itself (matching what `generate_mindmap`
        # always does in production) because it — not the grounding row, which can be purged
        # right along with its quote — is what source_absence resolves against.
        node = MindmapNode(client_id=a.client_id, source_activity_id=a.id, category="pattern",
                           ai_label="a label", state="confirmed", origin="ai")
        s.add(node)
        s.flush()
        s.add(MindmapNodeGrounding(
            node_id=node.id, source_activity_id=a.id, quote=quote, verification_stage="exact",
        ))
        s.commit()
        nid = str(node.id)
    return cid, aid, nid


def _node(c, cid, nid):
    return next(n for n in c.get(f"/v1/clients/{cid}/mindmap").json() if n["id"] == nid)


def test_a_node_whose_quote_survives_has_no_absence(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid, nid = _note_with_node(c, quote="Signed body.")
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _node(c, cid, nid)["source_absence"] is None


def test_a_purged_at_sign_quote_reports_deleted(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    cid, aid, nid = _note_with_node(c, quote="a passage she edited out")
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _node(c, cid, nid)["source_absence"] == {"reason": "deleted"}


def test_a_quote_deleted_long_after_sign_is_still_reported_deleted(migrated_db):
    """The activity's stamp at sign time was `kept` (a non-destruction outcome, since retention
    was on) — the reason must reflect the CURRENT stamp after the later on-demand delete, not
    something decided or cached at sign."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid, aid, nid = _note_with_node(c, quote="a passage she edited out")
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert _node(c, cid, nid)["source_absence"] is None, "quote still there before the delete"
    assert c.delete(f"/v1/activities/{aid}/source/therapist_source").status_code == 204
    assert _node(c, cid, nid)["source_absence"] == {"reason": "deleted"}


def test_an_unstamped_source_reports_unknown(migrated_db):
    c = make_authed_client(migrated_db)
    cid, aid, nid = _note_with_node(c, quote="a passage she edited out")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        s.query(MindmapNodeGrounding).filter_by(source_activity_id=a.id).delete()
        prov = dict(a.provenance or {})
        prov.pop("retention", None)
        a.provenance = prov
        s.add(a)
        s.commit()
    assert _node(c, cid, nid)["source_absence"] == {"reason": "unknown"}


def test_a_clinician_authored_node_has_no_absence(migrated_db):
    """A node she wrote herself never had a quote — reporting a deletion would fabricate one."""
    c = make_authed_client(migrated_db)
    cid, aid, _ = _note_with_node(c, quote="Signed body.")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        node = MindmapNode(client_id=a.client_id, category="pattern", ai_label="mine",
                           state="confirmed", origin="clinician")
        s.add(node)
        s.commit()
        nid = str(node.id)
    assert _node(c, cid, nid)["source_absence"] is None


def test_both_source_kinds_destroyed_at_different_times_still_reports_only_deleted(migrated_db):
    """No date to get wrong once `at` is gone: even with two destruction stamps, at two
    different times, on two different source kinds, the answer is the same undifferentiated
    "deleted" — there is nothing left in the payload that COULD misattribute a specific act."""
    c = make_authed_client(migrated_db)
    cid, aid, nid = _note_with_node(c, quote="a passage she edited out")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        stamp_retention(a, "therapist_source", "purged_at_sign",
                        at=datetime(2026, 1, 1, tzinfo=UTC))
        stamp_retention(a, "transcript", "discarded_at_review",
                        at=datetime(2026, 6, 1, tzinfo=UTC))
        s.add(a)
        s.query(MindmapNodeGrounding).filter_by(source_activity_id=a.id).delete()
        s.commit()
    absence = _node(c, cid, nid)["source_absence"]
    assert absence == {"reason": "deleted"}
    assert "at" not in absence


def test_a_multi_session_node_reports_deleted_not_the_creating_sessions_specific_stamp(migrated_db):
    """Created in session A, reinforcement CONFIRMED from a later session B — the node ends up
    holding groundings from both. Once every quote is purged (both A's own and B's, via each
    session's own purge), there is no record of which purge removed the LAST surviving quote.
    This is the exact case that would have reported A's specific stamp under the earlier,
    per-event implementation even though B's later, different deletion could be the more
    relevant one — the coarse contract declines to attribute it to either."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    cid, aid, nid = _note_with_node(c, quote="a passage from session A", text="capture A")
    bid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "capture B"},
    }).json()["id"]
    with SessionLocal() as s:
        b = s.get(Activity, uuid.UUID(bid))
        b.final_content = "Signed body B."
        s.add(b)
        reinforcement = MindmapReinforcement(
            target_node_id=uuid.UUID(nid), source_activity_id=b.id,
            quote="a passage from session B", verification_stage="exact",
            ai_reasoning="reinforces the same theme", state="suggested",
        )
        s.add(reinforcement)
        s.commit()
        rid = str(reinforcement.id)
    assert c.patch(f"/v1/mindmap/reinforcements/{rid}", json={"state": "confirmed"}).status_code == 200
    # Both quotes now exist (A's original + B's reinforcement) — signing each purges its own,
    # since neither quote is verbatim in that activity's own final_content.
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    assert c.post(f"/v1/activities/{bid}/sign").status_code == 200
    assert _node(c, cid, nid)["source_absence"] == {"reason": "deleted"}


def test_source_absence_reports_unknown_with_no_source_activity_id(migrated_db):
    """A direct unit check of the function's own None-guard — the reviewer noted this branch was
    never actually exercised (a clinician node's origin gate short-circuits before the function
    is ever called with None in the API-level tests above)."""
    with SessionLocal() as s:
        assert source_absence(s, None) == {"reason": "unknown"}


def test_source_absence_reports_unknown_for_a_missing_activity_row(migrated_db):
    """A direct unit check for a `source_activity_id` that does not resolve to any Activity row."""
    with SessionLocal() as s:
        assert source_absence(s, uuid.uuid4()) == {"reason": "unknown"}
