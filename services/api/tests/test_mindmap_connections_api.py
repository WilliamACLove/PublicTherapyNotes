# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Owner-scoped mindmap connection API: POST suggest (canonical-pair dedupe across ALL states,
incl. reversed — reject-remembered), GET list (excludes rejected + dismissed-endpoint), PATCH
confirm/reject, cross-user 404, audit receipt. Sync TestClient, cookie auth, respx-mocked
gateway."""

import json
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, MindmapConnection

CAPTURE = ("Client said she must be perfect or people leave. She also said she just doesn't try "
           "new things. And she needs them to like her.")

# Node candidates that all ground against CAPTURE (see mindmap Slice-1 grounding).
_NODES = "\n".join([
    json.dumps({"category": "Beliefs", "label": "Must be perfect", "quote": "she must be perfect or people leave"}),
    json.dumps({"category": "Strategies", "label": "Avoids new things", "quote": "she just doesn't try new things"}),
    json.dumps({"category": "Needs", "label": "Wants to be liked", "quote": "she needs them to like her"}),
]) + "\n"


def _client(migrated_db):
    return make_authed_client(migrated_db)


def _activity_with_nodes(c) -> tuple[str, list[dict]]:
    cid = c.post("/v1/clients", json={"identifier": "MMC", "name": "T"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": "2026-07-17", "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={"final_content": CAPTURE})
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(_NODES))
        nodes = c.post(f"/v1/activities/{aid}/mindmap").json()["nodes"]
    return aid, nodes


def _conns_env(nodes: list[dict], pairs: list[tuple[int, int]]):
    """Build a /v1/infer envelope proposing connections by 1-based node index."""
    lines = "\n".join(json.dumps({"from": a, "to": b, "reasoning": f"link {a}-{b}"}) for a, b in pairs) + "\n"
    return _env(lines)


def test_suggest_creates_suggested_connections(migrated_db):
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    assert len(nodes) == 3
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2), (2, 3)]))
        resp = c.post(f"/v1/activities/{aid}/mindmap/connections")
    assert resp.status_code == 201
    conns = resp.json()
    assert len(conns) == 2
    assert all(x["state"] == "suggested" and x["ai_suggested"] is True for x in conns)
    assert all(x["from_label"] and x["to_label"] and x["ai_reasoning"] for x in conns)


def test_confirm_then_get_shows_established(migrated_db):
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        conn = c.post(f"/v1/activities/{aid}/mindmap/connections").json()[0]
    confirmed = c.patch(f"/v1/mindmap/connections/{conn['id']}", json={"state": "confirmed"})
    assert confirmed.status_code == 200 and confirmed.json()["state"] == "confirmed"
    got = c.get(f"/v1/activities/{aid}/mindmap/connections").json()
    assert [x["state"] for x in got] == ["confirmed"]


def test_reject_remembered_reversed_pair_not_resuggested(migrated_db):
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        conn = c.post(f"/v1/activities/{aid}/mindmap/connections").json()[0]
    assert c.patch(f"/v1/mindmap/connections/{conn['id']}", json={"state": "rejected"}).status_code == 200

    # rejected pair is hidden from GET
    assert c.get(f"/v1/activities/{aid}/mindmap/connections").json() == []

    # re-suggest proposing the SAME pair REVERSED (2->1) must NOT create a new row
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(2, 1)]))
        again = c.post(f"/v1/activities/{aid}/mindmap/connections").json()
    assert again == []
    # Scope the count to THIS test's own activity nodes: `migrated_db` is session-scoped
    # (see conftest.py), so an unscoped table-wide count() would be polluted by connections
    # other tests in this file already created. Repo convention (test_audit_endpoints.py,
    # test_activities.py) is to always filter by the owning id for exactly this reason.
    node_ids = [uuid.UUID(n["id"]) for n in nodes]
    with SessionLocal() as s:
        assert s.query(MindmapConnection).filter(
            MindmapConnection.from_node_id.in_(node_ids)
        ).count() == 1  # still the single rejected row


def test_patch_rejects_invalid_state(migrated_db):
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        conn = c.post(f"/v1/activities/{aid}/mindmap/connections").json()[0]
    assert c.patch(f"/v1/mindmap/connections/{conn['id']}", json={"state": "bogus"}).status_code == 422


def test_dismissed_endpoint_connection_hidden(migrated_db):
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        c.post(f"/v1/activities/{aid}/mindmap/connections")
    # dismiss node 1 -> its connection drops out of the list
    c.patch(f"/v1/mindmap/nodes/{nodes[0]['id']}", json={"state": "dismissed"})
    assert c.get(f"/v1/activities/{aid}/mindmap/connections").json() == []


def test_cross_user_404(migrated_db):
    owner = _client(migrated_db)
    aid, nodes = _activity_with_nodes(owner)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        conn = owner.post(f"/v1/activities/{aid}/mindmap/connections").json()[0]

    intruder = _client(migrated_db)
    assert intruder.get(f"/v1/activities/{aid}/mindmap/connections").status_code == 404
    assert intruder.post(f"/v1/activities/{aid}/mindmap/connections").status_code == 404
    assert intruder.patch(f"/v1/mindmap/connections/{conn['id']}", json={"state": "confirmed"}).status_code == 404


def test_suggest_call_lands_in_model_audit(migrated_db):
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        c.post(f"/v1/activities/{aid}/mindmap/connections")
    audit = c.get(f"/v1/activities/{aid}/audit").json()
    labels = [call["label"] for call in audit["calls"]]
    assert "mindmap-connections" in labels
    assert "mindmap-extract" in labels  # the node-extract call is preserved, not clobbered


def test_suggest_on_signed_note_does_not_repopulate_model_audit(migrated_db):
    # sign() nulls model_audit and flips status; get_audit only serves drafts. Suggesting
    # connections on a signed note must NOT re-write PHI (node labels/quotes in the prompt)
    # back onto the signed row — the mindmap stays available (reflection aid), but its audit
    # trail is not re-captured post-sign.
    c = _client(migrated_db)
    aid, nodes = _activity_with_nodes(c)
    with SessionLocal() as s:  # mimic the post-sign state
        a = s.get(Activity, uuid.UUID(aid))
        a.status = "signed"
        a.model_audit = None
        s.commit()

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conns_env(nodes, [(1, 2)]))
        resp = c.post(f"/v1/activities/{aid}/mindmap/connections")
    assert resp.status_code == 201
    assert len(resp.json()) == 1  # connections still work on a signed note (never sign-gated)

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.model_audit is None  # NOT re-populated with PHI on the signed row
