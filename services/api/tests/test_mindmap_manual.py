# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Slice 5d manual editing: hard-delete a node (cascades), add a clinician-authored node,
add a manual connection. Sync TestClient, cookie auth; nodes/connections created directly via
SessionLocal (no model call — manual editing is local)."""

import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import (
    MindmapConnection,
    MindmapNode,
    MindmapNodeGrounding,
    MindmapReinforcement,
)


def _client_id(c):
    return c.post("/v1/clients", json={"identifier": "M", "name": "Dana Lee"}).json()["id"]


def _add_ai_node(c, cid, *, category="Beliefs", label="AI insight", quote="she must be perfect"):
    """Create a real Activity (a grounding is a verbatim quote FROM a session — its
    source_activity_id is NOT NULL, so it needs a real row), then an AI node + one grounding
    against it directly (no model call)."""
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": quote, "session_date": "2026-07-21", "location": "In-Person"},
    }).json()["id"]
    with SessionLocal() as s:
        n = MindmapNode(client_id=uuid.UUID(cid), source_activity_id=uuid.UUID(aid), category=category,
                        ai_label=label, state="unconfirmed", origin="ai")
        s.add(n)
        s.flush()
        s.add(MindmapNodeGrounding(node_id=n.id, source_activity_id=uuid.UUID(aid), quote=quote,
                                   verification_stage="exact"))
        s.commit()
        return str(n.id)


def test_delete_node_hard_deletes_and_cascades(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    a = _add_ai_node(c, cid, quote="quote A")
    b = _add_ai_node(c, cid, category="Values", label="B", quote="quote B")
    # a reinforcement targeting a is a claim FROM a session too — needs its own real activity
    reinf_aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "reinf quote", "session_date": "2026-07-21", "location": "In-Person"},
    }).json()["id"]
    # a connection between a and b
    with SessionLocal() as s:
        lo, hi = sorted([uuid.UUID(a), uuid.UUID(b)], key=str)
        s.add(MindmapConnection(from_node_id=lo, to_node_id=hi, ai_suggested=True,
                                ai_reasoning="r", state="confirmed"))
        s.add(MindmapReinforcement(target_node_id=uuid.UUID(a), source_activity_id=uuid.UUID(reinf_aid),
                                   quote="reinf quote", verification_stage="exact",
                                   ai_reasoning="rr", state="suggested"))
        s.commit()
    r = c.delete(f"/v1/mindmap/nodes/{a}")
    assert r.status_code == 204
    with SessionLocal() as s:
        assert s.get(MindmapNode, uuid.UUID(a)) is None                      # node gone
        assert s.query(MindmapNodeGrounding).filter_by(node_id=uuid.UUID(a)).count() == 0  # grounding cascaded
        assert s.query(MindmapConnection).filter_by(from_node_id=lo, to_node_id=hi).count() == 0  # connection cascaded
        assert s.query(MindmapReinforcement).filter_by(target_node_id=uuid.UUID(a)).count() == 0  # reinforcement cascaded
        assert s.get(MindmapNode, uuid.UUID(b)) is not None                  # the other node survives


def test_delete_node_cross_user_404(migrated_db):
    owner = make_authed_client(migrated_db)
    cid = _client_id(owner)
    a = _add_ai_node(owner, cid)
    intruder = make_authed_client(migrated_db)
    assert intruder.delete(f"/v1/mindmap/nodes/{a}").status_code == 404
    with SessionLocal() as s:
        assert s.get(MindmapNode, uuid.UUID(a)) is not None  # not deleted


def test_add_manual_node(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    r = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Values", "label": "Wants stability"})
    assert r.status_code == 201
    node = r.json()
    assert node["origin"] == "clinician"
    assert node["clinician_label"] == "Wants stability"
    assert node["ai_label"] == ""
    assert node["state"] == "confirmed"
    assert node["quote"] == "" and node["groundings"] == []   # no quote — it's the clinician's own
    assert node["source_activity_id"] is None
    # appears in the client aggregate
    agg = c.get(f"/v1/clients/{cid}/mindmap").json()
    assert any(n["id"] == node["id"] for n in agg)


def test_add_manual_node_invalid_category_422(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    assert c.post(f"/v1/clients/{cid}/mindmap/nodes",
                  json={"category": "Nonsense", "label": "x"}).status_code == 422


def test_add_manual_node_cross_user_404(migrated_db):
    owner = make_authed_client(migrated_db)
    cid = _client_id(owner)
    intruder = make_authed_client(migrated_db)
    assert intruder.post(f"/v1/clients/{cid}/mindmap/nodes",
                         json={"category": "Values", "label": "x"}).status_code == 404


def test_add_manual_node_empty_label_422(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    assert c.post(f"/v1/clients/{cid}/mindmap/nodes",
                  json={"category": "Values", "label": ""}).status_code == 422
    assert c.post(f"/v1/clients/{cid}/mindmap/nodes",
                  json={"category": "Values", "label": "   "}).status_code == 422


def test_manual_node_on_one_client_does_not_leak_into_another_clients_per_session_view(migrated_db):
    """Negative isolation: a manual node added to client A must never appear in client B's
    per-session mindmap, even though the per-session query ORs in client-scoped manual nodes."""
    c = make_authed_client(migrated_db)
    cid_a = _client_id(c)
    node_a = c.post(f"/v1/clients/{cid_a}/mindmap/nodes",
                    json={"category": "Values", "label": "A's note"}).json()
    cid_b = c.post("/v1/clients", json={"identifier": "N", "name": "Other Client"}).json()["id"]
    aid_b = c.post("/v1/activities", json={
        "client_id": cid_b, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "hi", "session_date": "2026-07-21", "location": "In-Person"},
    }).json()["id"]
    per_session_b = c.get(f"/v1/activities/{aid_b}/mindmap").json()
    assert all(n["id"] != node_a["id"] for n in per_session_b)


def test_manual_node_appears_in_per_session_view(migrated_db):
    """B5: a client-level manual node shows in a per-session mindmap GET for that client."""
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "hi", "session_date": "2026-07-21", "location": "In-Person"},
    }).json()["id"]
    node = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Values", "label": "Standing note"}).json()
    per_session = c.get(f"/v1/activities/{aid}/mindmap").json()
    assert any(n["id"] == node["id"] for n in per_session)


def test_add_manual_connection(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    n1 = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Values", "label": "A"}).json()["id"]
    n2 = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Beliefs", "label": "B"}).json()["id"]
    r = c.post(f"/v1/clients/{cid}/mindmap/connections/manual",
               json={"from_node_id": n1, "to_node_id": n2})
    assert r.status_code == 201
    conn = r.json()
    assert conn["ai_suggested"] is False and conn["state"] == "confirmed"
    # shows in the client connections list
    conns = c.get(f"/v1/clients/{cid}/mindmap/connections").json()
    assert len(conns) == 1


def test_add_manual_connection_self_loop_422(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    n1 = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Values", "label": "A"}).json()["id"]
    assert c.post(f"/v1/clients/{cid}/mindmap/connections/manual",
                  json={"from_node_id": n1, "to_node_id": n1}).status_code == 422


def test_manual_connection_upserts_over_a_rejected_pair(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    n1 = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Values", "label": "A"}).json()["id"]
    n2 = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Beliefs", "label": "B"}).json()["id"]
    lo, hi = sorted([uuid.UUID(n1), uuid.UUID(n2)], key=str)
    with SessionLocal() as s:  # a prior AI-rejected pair, carrying the model's stale reasoning
        s.add(MindmapConnection(from_node_id=lo, to_node_id=hi, ai_suggested=True,
                                ai_reasoning="model said...", state="rejected"))
        s.commit()
    r = c.post(f"/v1/clients/{cid}/mindmap/connections/manual",
               json={"from_node_id": n1, "to_node_id": n2})
    assert r.status_code == 201 and r.json()["state"] == "confirmed" and r.json()["ai_suggested"] is False
    assert r.json()["ai_reasoning"] == ""  # A3: a manual connection carries no AI reasoning, even upserted
    with SessionLocal() as s:  # still ONE row (upserted, not a duplicate)
        row = s.query(MindmapConnection).filter_by(from_node_id=lo, to_node_id=hi).one()
        assert row.ai_reasoning == ""


def test_add_manual_connection_node_from_another_client_404(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client_id(c)
    other = c.post("/v1/clients", json={"identifier": "O", "name": "Other"}).json()["id"]
    n1 = c.post(f"/v1/clients/{cid}/mindmap/nodes", json={"category": "Values", "label": "A"}).json()["id"]
    n_other = c.post(f"/v1/clients/{other}/mindmap/nodes", json={"category": "Values", "label": "X"}).json()["id"]
    assert c.post(f"/v1/clients/{cid}/mindmap/connections/manual",
                  json={"from_node_id": n1, "to_node_id": n_other}).status_code == 404
