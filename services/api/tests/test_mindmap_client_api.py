# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Per-client aggregate mindmap (Slice 4a): GET client nodes across sessions with session-date
attribution; client-wide connection suggest (cross-session) with reject-remembered; reset; owner
scope; NO fabricated model_audit receipt. Sync TestClient, cookie auth, respx-mocked gateway."""

import json
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, MindmapConnection

CAP_A = "In session one she said she must be perfect or people leave."
CAP_B = "In session two she said she just does not try new things anymore."
NODE_A = json.dumps({"category": "Beliefs", "label": "Must be perfect", "quote": "she must be perfect or people leave"}) + "\n"
NODE_B = json.dumps({"category": "Strategies", "label": "Avoids new things", "quote": "she just does not try new things anymore"}) + "\n"


def _client(migrated_db):
    return make_authed_client(migrated_db)


def _mk_client(c) -> str:
    return c.post("/v1/clients", json={"identifier": "AGG", "name": "T"}).json()["id"]


def _mk_session(c, cid: str, text: str, node_env: str, date: str) -> str:
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": date, "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={"final_content": text})
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(node_env))
        c.post(f"/v1/activities/{aid}/mindmap")
    return aid


def _two_session_client(c) -> tuple[str, str, str]:
    cid = _mk_client(c)
    a = _mk_session(c, cid, CAP_A, NODE_A, "2026-07-01")
    b = _mk_session(c, cid, CAP_B, NODE_B, "2026-07-08")
    return cid, a, b


def test_client_mindmap_aggregates_sessions_with_dates(migrated_db):
    c = _client(migrated_db)
    cid, a, b = _two_session_client(c)
    nodes = c.get(f"/v1/clients/{cid}/mindmap").json()
    assert len(nodes) == 2
    by_label = {n["ai_label"]: n for n in nodes}
    assert by_label["Must be perfect"]["session_date"] == "2026-07-01"
    assert by_label["Avoids new things"]["session_date"] == "2026-07-08"
    assert by_label["Must be perfect"]["source_activity_id"] == a
    assert by_label["Avoids new things"]["source_activity_id"] == b


def _conn_env(pairs):
    return _env("\n".join(json.dumps({"from": x, "to": y, "reasoning": "link"}) for x, y in pairs) + "\n")


def test_client_suggest_creates_cross_session_connection(migrated_db):
    c = _client(migrated_db)
    cid, _a, _b = _two_session_client(c)
    node_ids = {n["id"] for n in c.get(f"/v1/clients/{cid}/mindmap").json()}
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conn_env([(1, 2)]))
        conns = c.post(f"/v1/clients/{cid}/mindmap/connections").json()
    assert len(conns) == 1
    assert {conns[0]["from_node_id"], conns[0]["to_node_id"]} == node_ids  # spans the two sessions


def test_client_suggest_writes_no_model_audit(migrated_db):
    c = _client(migrated_db)
    cid, a, b = _two_session_client(c)
    # `a`/`b` already carry a LEGITIMATE model_audit entry from their own per-activity
    # mindmap-extract call (made during `_two_session_client` setup) -- that's real, tested
    # elsewhere (test_mindmap_api.py::test_post_mindmap_extract_call_lands_in_model_audit).
    # The invariant under test here is narrower: the CLIENT-LEVEL connections suggest must not
    # attach a false receipt to either activity, i.e. it must leave model_audit UNCHANGED --
    # not that it must be None (asserting None would conflate the two and can never hold).
    with SessionLocal() as s:
        before = {aid: s.get(Activity, uuid.UUID(aid)).model_audit for aid in (a, b)}
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conn_env([(1, 2)]))
        c.post(f"/v1/clients/{cid}/mindmap/connections")
    with SessionLocal() as s:  # NO false receipt added to any of the client's activities
        for aid in (a, b):
            assert s.get(Activity, uuid.UUID(aid)).model_audit == before[aid]


def test_client_reject_remembered_reversed_not_resuggested(migrated_db):
    c = _client(migrated_db)
    cid, _a, _b = _two_session_client(c)
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conn_env([(1, 2)]))
        conn = c.post(f"/v1/clients/{cid}/mindmap/connections").json()[0]
    assert c.patch(f"/v1/mindmap/connections/{conn['id']}", json={"state": "rejected"}).status_code == 200
    assert c.get(f"/v1/clients/{cid}/mindmap/connections").json() == []
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_conn_env([(2, 1)]))
        again = c.post(f"/v1/clients/{cid}/mindmap/connections").json()
    assert again == []
    with SessionLocal() as s:
        node_ids = [uuid.UUID(n["id"]) for n in c.get(f"/v1/clients/{cid}/mindmap").json()]
        assert s.query(MindmapConnection).filter(MindmapConnection.from_node_id.in_(node_ids)).count() == 1


def test_client_reset_layout_clears_positions(migrated_db):
    c = _client(migrated_db)
    cid, _a, _b = _two_session_client(c)
    node_id = c.get(f"/v1/clients/{cid}/mindmap").json()[0]["id"]
    c.patch(f"/v1/mindmap/nodes/{node_id}", json={"pos_x": 0.3, "pos_y": 0.4})
    resp = c.post(f"/v1/clients/{cid}/mindmap/reset-layout")
    assert resp.status_code == 200
    assert all(n["pos_x"] is None and n["pos_y"] is None for n in resp.json())


def test_client_endpoints_cross_user_404(migrated_db):
    owner = _client(migrated_db)
    cid, _a, _b = _two_session_client(owner)
    intruder = _client(migrated_db)
    assert intruder.get(f"/v1/clients/{cid}/mindmap").status_code == 404
    assert intruder.get(f"/v1/clients/{cid}/mindmap/connections").status_code == 404
    assert intruder.post(f"/v1/clients/{cid}/mindmap/connections").status_code == 404
    assert intruder.post(f"/v1/clients/{cid}/mindmap/reset-layout").status_code == 404
