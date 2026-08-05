# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Owner-scoped mindmap API: POST generate (preserves prior curation on re-POST), GET
list, PATCH confirm/edit/dismiss, cross-user 404 (sync TestClient, cookie auth, respx-
mocked gateway — see test_activities.py for the pattern)."""

import json
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, MindmapNode, MindmapNodeGrounding

CAPTURE = "Client said she feels like she must be perfect or people will leave. She also values honesty."


def _client(migrated_db):
    return make_authed_client(migrated_db)


def _mk_activity_with_capture(c, text: str = CAPTURE) -> tuple[str, str]:
    cid = c.post("/v1/clients", json={"identifier": "MM1", "name": "T"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": "2026-07-17", "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={"final_content": text})
    return cid, aid


# One grounded candidate (verbatim-ish, will pass tolerant verification) and one
# fabricated candidate whose quote appears nowhere in CAPTURE (must be dropped).
_CANDIDATES = "\n".join([
    json.dumps({"category": "Beliefs", "label": "Must be perfect to be accepted",
                "quote": "she must be perfect or people will leave"}),
    json.dumps({"category": "Beliefs", "label": "Fabricated",
                "quote": "the client is a pilot who flies planes"}),
]) + "\n"


def test_post_generates_only_grounded_nodes(migrated_db):
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        resp = c.post(f"/v1/activities/{aid}/mindmap")
    assert resp.status_code == 201
    nodes = resp.json()["nodes"]
    assert len(nodes) == 1
    assert nodes[0]["ai_label"] == "Must be perfect to be accepted"
    assert nodes[0]["category"] == "Beliefs"
    assert nodes[0]["state"] == "unconfirmed"
    assert nodes[0]["quote"] == "she must be perfect or people will leave"
    assert nodes[0]["verification_stage"] in ("exact", "tolerant")

    with SessionLocal() as s:
        db_nodes = s.query(MindmapNode).filter_by(source_activity_id=uuid.UUID(aid)).all()
        assert len(db_nodes) == 1
        groundings = s.query(MindmapNodeGrounding).filter_by(node_id=db_nodes[0].id).all()
        assert len(groundings) == 1


def test_generates_from_the_note_when_capture_is_empty(migrated_db):
    """The Part-C failure: a recorded session has an EMPTY typed capture; the content is in
    the (signed) note. The mindmap must ground on the note, not the empty capture."""
    c = _client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "MM-REC", "name": "T"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": "2026-07-24", "location": "In-Person"},
    }).json()["id"]
    # the note carries the content (as a recorded-session note does); capture stays empty
    c.put(f"/v1/activities/{aid}", json={"final_content": CAPTURE})
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        resp = c.post(f"/v1/activities/{aid}/mindmap")
    assert resp.status_code == 201
    nodes = resp.json()["nodes"]
    # the grounded candidate becomes a node; the fabricated one (quote not in the note) is dropped
    assert len(nodes) == 1
    assert nodes[0]["quote"] == "she must be perfect or people will leave"
    # and it is a verbatim span of the NOTE
    assert nodes[0]["quote"] in CAPTURE


def test_get_lists_generated_nodes(migrated_db):
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        c.post(f"/v1/activities/{aid}/mindmap")

    got = c.get(f"/v1/activities/{aid}/mindmap")
    assert got.status_code == 200
    nodes = got.json()
    assert len(nodes) == 1
    assert nodes[0]["ai_label"] == "Must be perfect to be accepted"


def test_patch_confirms_edits_and_dismisses(migrated_db):
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        node = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"][0]
    node_id = node["id"]

    confirmed = c.patch(f"/v1/mindmap/nodes/{node_id}", json={"state": "confirmed"})
    assert confirmed.status_code == 200
    assert confirmed.json()["state"] == "confirmed"

    edited = c.patch(f"/v1/mindmap/nodes/{node_id}", json={"clinician_label": "Perfectionism belief"})
    assert edited.status_code == 200
    assert edited.json()["clinician_label"] == "Perfectionism belief"
    assert edited.json()["state"] == "confirmed"  # unrelated field untouched

    dismissed = c.patch(f"/v1/mindmap/nodes/{node_id}", json={"state": "dismissed"})
    assert dismissed.status_code == 200
    assert dismissed.json()["state"] == "dismissed"

    with SessionLocal() as s:
        db_node = s.get(MindmapNode, uuid.UUID(node_id))
        assert db_node.state == "dismissed"
        assert db_node.clinician_label == "Perfectionism belief"


def test_patch_rejects_invalid_state_and_category(migrated_db):
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        node = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"][0]
    node_id = node["id"]

    assert c.patch(f"/v1/mindmap/nodes/{node_id}", json={"state": "bogus"}).status_code == 422
    assert c.patch(f"/v1/mindmap/nodes/{node_id}", json={"category": "NotReal"}).status_code == 422


def test_repost_preserves_confirmed_node_no_duplicate_or_reset(migrated_db):
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        first = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"]
    assert len(first) == 1
    node_id = first[0]["id"]

    c.patch(f"/v1/mindmap/nodes/{node_id}", json={"state": "confirmed", "clinician_label": "Kept as-is"})

    # Re-POST with the SAME candidate (same category+quote) — must not duplicate or
    # reset the now-confirmed, clinician-edited node.
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        second = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"]

    assert len(second) == 1
    assert second[0]["id"] == node_id
    assert second[0]["state"] == "confirmed"
    assert second[0]["clinician_label"] == "Kept as-is"

    with SessionLocal() as s:
        db_nodes = s.query(MindmapNode).filter_by(source_activity_id=uuid.UUID(aid)).all()
        assert len(db_nodes) == 1
        assert db_nodes[0].state == "confirmed"


def test_cross_user_get_and_patch_404(migrated_db):
    owner = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(owner)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        node = owner.post(f"/v1/activities/{aid}/mindmap").json()["nodes"][0]
    node_id = node["id"]

    intruder = _client(migrated_db)

    assert intruder.get(f"/v1/activities/{aid}/mindmap").status_code == 404
    assert intruder.post(f"/v1/activities/{aid}/mindmap").status_code == 404
    assert intruder.patch(f"/v1/mindmap/nodes/{node_id}", json={"state": "confirmed"}).status_code == 404

    # the owner's node/activity must be untouched by the intruder's attempts
    with SessionLocal() as s:
        db_node = s.get(MindmapNode, uuid.UUID(node_id))
        assert db_node.state == "unconfirmed"


def test_post_mindmap_extract_call_lands_in_model_audit(migrated_db):
    # Prior note-generation audit calls must be preserved (extended, not clobbered) when
    # the mindmap-extract call is appended.
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.model_audit = [{
            "label": "synthesis", "egress": False, "provider": "local", "tier": 1,
            "sent": "x", "response": "y",
        }]
        s.commit()

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        resp = c.post(f"/v1/activities/{aid}/mindmap")
    assert resp.status_code == 201

    audit = c.get(f"/v1/activities/{aid}/audit").json()
    assert audit["status"] == "available"
    labels = [call["label"] for call in audit["calls"]]
    assert "mindmap-extract" in labels
    assert "synthesis" in labels  # prior note-gen call preserved, not clobbered
    mm_call = next(call for call in audit["calls"] if call["label"] == "mindmap-extract")
    assert mm_call["provider"] == "local"


def test_generate_on_signed_note_does_not_repopulate_model_audit(migrated_db):
    # sign() nulls model_audit + flips status; get_audit only serves drafts. Re-generating
    # a mindmap on a signed note must NOT re-write PHI (the extract prompt's labels/quotes)
    # onto the signed row — the mindmap stays available (reflection aid, never sign-gated),
    # but its audit trail is not re-captured post-sign.
    c = _client(migrated_db)
    _cid, aid = _mk_activity_with_capture(c)
    with SessionLocal() as s:  # mimic the post-sign state
        a = s.get(Activity, uuid.UUID(aid))
        a.status = "signed"
        a.model_audit = None
        s.commit()

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        resp = c.post(f"/v1/activities/{aid}/mindmap")
    assert resp.status_code == 201
    assert len(resp.json()["nodes"]) == 1  # mindmap still works on a signed note

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.model_audit is None  # NOT re-populated with PHI on the signed row


def _make_node(c) -> tuple[str, str]:
    """Generate one grounded node and return (activity_id, node_id)."""
    _cid, aid = _mk_activity_with_capture(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_CANDIDATES))
        node = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"][0]
    return aid, node["id"]


def test_patch_persists_position(migrated_db):
    c = _client(migrated_db)
    _aid, node_id = _make_node(c)
    resp = c.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 0.25, "pos_y": 0.75})
    assert resp.status_code == 200
    assert resp.json()["pos_x"] == 0.25
    assert resp.json()["pos_y"] == 0.75
    with SessionLocal() as s:
        n = s.get(MindmapNode, uuid.UUID(node_id))
        assert n.pos_x == 0.25 and n.pos_y == 0.75


def test_position_patch_is_field_isolated(migrated_db):
    # A drag-save must not disturb state/clinician_label/category.
    c = _client(migrated_db)
    _aid, node_id = _make_node(c)
    c.patch(f"/v1/mindmap/nodes/{node_id}", json={"state": "confirmed", "clinician_label": "Kept"})
    resp = c.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 0.1, "pos_y": 0.2})
    assert resp.status_code == 200
    body = resp.json()
    assert body["pos_x"] == 0.1 and body["pos_y"] == 0.2
    assert body["state"] == "confirmed"          # untouched
    assert body["clinician_label"] == "Kept"     # untouched


def test_position_out_of_range_422(migrated_db):
    c = _client(migrated_db)
    _aid, node_id = _make_node(c)
    assert c.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 1.5, "pos_y": 0.5}).status_code == 422
    assert c.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 0.5, "pos_y": -0.1}).status_code == 422


def test_reset_layout_clears_positions(migrated_db):
    c = _client(migrated_db)
    aid, node_id = _make_node(c)
    c.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 0.3, "pos_y": 0.4})
    resp = c.post(f"/v1/activities/{aid}/mindmap/reset-layout")
    assert resp.status_code == 200
    assert all(n["pos_x"] is None and n["pos_y"] is None for n in resp.json())
    with SessionLocal() as s:
        n = s.get(MindmapNode, uuid.UUID(node_id))
        assert n.pos_x is None and n.pos_y is None


def test_position_and_reset_cross_user_404(migrated_db):
    owner = _client(migrated_db)
    aid, node_id = _make_node(owner)
    intruder = _client(migrated_db)
    assert intruder.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 0.1, "pos_y": 0.1}).status_code == 404
    assert intruder.post(f"/v1/activities/{aid}/mindmap/reset-layout").status_code == 404


def test_extraction_uses_the_clients_framework(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "FW", "name": "T"}).json()["id"]
    # switch this client to CBT directly (the PUT endpoint is Task 2)
    from app.models import Client
    with SessionLocal() as s:
        s.get(Client, uuid.UUID(cid)).mindmap_framework = "cbt"
        s.commit()
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": "2026-07-19", "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={
        "final_content": "She said she feels anxious and also that she must be perfect."
    })
    env = _env("\n".join([
        json.dumps({"category": "Thoughts", "label": "Perfectionism", "quote": "she must be perfect"}),   # CBT -> kept
        json.dumps({"category": "Beliefs", "label": "Narrative cat", "quote": "she feels anxious"}),       # non-CBT category -> dropped
    ]) + "\n")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=env)
        nodes = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"]
    cats = [n["category"] for n in nodes]
    assert "Thoughts" in cats and "Beliefs" not in cats


def _mk_activity(c, cid, text):
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": "2026-07-20", "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={"final_content": text})
    return aid


def test_local_default_body_is_byte_identical(migrated_db):
    """No model param -> today's local Tier-1 /v1/infer body (no model/known_entities/activity_type)."""
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "L", "name": "Dana Lee"}).json()["id"]
    aid = _mk_activity(c, cid, "She said she must be perfect. She values honesty.")
    env = _env("\n".join([
        json.dumps({"category": "Beliefs", "label": "Perfectionism", "quote": "she must be perfect"}),
    ]) + "\n")
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=env)
        c.post(f"/v1/activities/{aid}/mindmap")
    body = json.loads(route.calls[0].request.content)
    assert body["provider"] == "local" and body["minimum_inference_tier"] == 1
    assert "model" not in body and "known_entities" not in body


def test_cloud_model_threads_target_to_both_passes(migrated_db):
    """A ?model=<cloud> generation carries the model + client known_entities on EVERY gateway call
    (extraction AND, when there are existing nodes, the reinforcement pass)."""
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "C", "name": "Jordan Vance"}).json()["id"]
    # first session -> creates a node so the SECOND session's generate also runs the reinforcement pass
    a1 = _mk_activity(c, cid, "Jordan said he feels he must be perfect.")
    env1 = _env(json.dumps({"category": "Beliefs", "label": "Perfectionism", "quote": "he must be perfect"}) + "\n")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=env1)
        c.post(f"/v1/activities/{a1}/mindmap")
    # second session, cloud: extraction returns a new node, reinforcement reinforces the existing one
    a2 = _mk_activity(c, cid, "Jordan again said he must be perfect and feels anxious.")
    ext = _env(json.dumps({"category": "Beliefs", "label": "Anxiety", "quote": "feels anxious"}) + "\n",
               headers={"X-TN-Egress": "true", "X-TN-Provider": "anthropic", "X-TN-Tier": "4",
                        "X-TN-Entities-Redacted": "1"})
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=ext)
        c.post(f"/v1/activities/{a2}/mindmap?model=claude-opus-4-8")
    assert route.call_count >= 2  # extraction + reinforcement
    for call in route.calls:
        body = json.loads(call.request.content)
        assert body["model"] == "claude-opus-4-8"
        assert "Jordan Vance" in body["known_entities"]  # client entity attached for the firewall


def test_cloud_cannot_inject_an_ungrounded_node(migrated_db):
    """The honesty anchor: even on a cloud generation, a candidate whose quote does not appear
    verbatim in the session text is DROPPED (local deterministic grounding, unchanged)."""
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "G", "name": "Sam Reed"}).json()["id"]
    aid = _mk_activity(c, cid, "She said she feels anxious about work.")
    env = _env("\n".join([
        json.dumps({"category": "Beliefs", "label": "Grounded", "quote": "she feels anxious about work"}),  # verbatim -> kept
        json.dumps({"category": "Beliefs", "label": "Hallucinated", "quote": "she is planning a vacation"}),  # not in text -> dropped
    ]) + "\n", headers={"X-TN-Egress": "true", "X-TN-Provider": "anthropic", "X-TN-Tier": "4",
                        "X-TN-Entities-Redacted": "1"})
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=env)
        nodes = c.post(f"/v1/activities/{aid}/mindmap?model=claude-opus-4-8").json()["nodes"]
    labels = [n["ai_label"] for n in nodes]
    assert "Grounded" in labels and "Hallucinated" not in labels


def test_node_reports_session_count_and_groundings(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "MMG", "name": "T"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": "2026-07-17", "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={"final_content": "She said she must be perfect."})
    nodes_env = _env(json.dumps({"category": "Beliefs", "label": "Must be perfect", "quote": "she must be perfect"}) + "\n")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=nodes_env)
        nodes = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"]
    assert len(nodes) == 1
    n = nodes[0]
    assert n["session_count"] == 1
    assert len(n["groundings"]) == 1
    assert n["groundings"][0]["quote"] == "she must be perfect"
    assert n["groundings"][0]["session_date"] == "2026-07-17"


def test_local_generation_returns_truthful_local_provenance(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "LP", "name": "Dana Lee"}).json()["id"]
    aid = _mk_activity(c, cid, "She said she must be perfect.")
    env = _env(json.dumps({"category": "Beliefs", "label": "P", "quote": "she must be perfect"}) + "\n")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=env)
        body = c.post(f"/v1/activities/{aid}/mindmap").json()
    assert isinstance(body["nodes"], list) and len(body["nodes"]) == 1
    prov = body["provenance"]
    assert prov["egress"] is False and prov["provider"] == "local"
    assert prov["tier"] == 1 and prov["entities_redacted"] == 0


def test_cloud_generation_returns_truthful_aggregated_provenance(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "CP", "name": "Jordan Vance"}).json()["id"]
    a1 = _mk_activity(c, cid, "Jordan said he must be perfect.")
    env1 = _env(json.dumps({"category": "Beliefs", "label": "P", "quote": "he must be perfect"}) + "\n")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=env1)
        c.post(f"/v1/activities/{a1}/mindmap")
    a2 = _mk_activity(c, cid, "Jordan again said he must be perfect and feels anxious.")
    ext = _env(json.dumps({"category": "Beliefs", "label": "A", "quote": "feels anxious"}) + "\n",
               headers={"X-TN-Egress": "true", "X-TN-Provider": "anthropic", "X-TN-Tier": "4",
                        "X-TN-Entities-Redacted": "2"})
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=ext)
        body = c.post(f"/v1/activities/{a2}/mindmap?model=claude-opus-4-8").json()
    prov = body["provenance"]
    assert prov["egress"] is True and prov["provider"] == "anthropic" and prov["tier"] == 4
    assert prov["entities_redacted"] == 4  # 2 per call * 2 calls (extraction + reinforcement) = aggregated total
