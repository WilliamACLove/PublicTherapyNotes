# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Owner-scoped mindmap reinforcement API (Slice 4b): the per-session delta POST proposes
reinforcements of existing client nodes; ungrounded quotes are dropped; reject-remembered on
(target,quote); confirm writes a grounding on the target and NEVER rewrites the node; cross-user 404.
Sync TestClient, cookie auth, respx-mocked gateway."""

import json
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, MindmapReinforcement

S1 = "She said she must be perfect or people leave. She just doesn't try new things."
S2 = "Again she told me she must be perfect, always."   # reinforces the "perfect" belief

_S1_NODES = "\n".join([
    json.dumps({"category": "Beliefs", "label": "Must be perfect", "quote": "she must be perfect or people leave"}),
    json.dumps({"category": "Strategies", "label": "Avoids new things", "quote": "she just doesn't try new things"}),
]) + "\n"


def _client(migrated_db):
    return make_authed_client(migrated_db)


def _new_client_id(c) -> str:
    return c.post("/v1/clients", json={"identifier": "MMR", "name": "T"}).json()["id"]


def _session(c, cid, text, date):
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "", "session_date": date, "location": "In-Person"},
    }).json()["id"]
    # The mindmap grounds on the NOTE now — put the source text there (was: inputs["text"]).
    c.put(f"/v1/activities/{aid}", json={"final_content": text})
    return aid


def _mindmap(c, aid, node_env, reinforce_env):
    """POST the delta: the route makes TWO gateway calls (extract nodes, then reinforcements).
    respx side_effect returns them in order."""
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            side_effect=[node_env, reinforce_env]
        )
        return c.post(f"/v1/activities/{aid}/mindmap").json()


def _reinf_env(target_handle, quote, reasoning="reinforces the theme"):
    return _env(json.dumps({"target": target_handle, "quote": quote, "reasoning": reasoning}) + "\n")


def test_delta_creates_suggested_reinforcement_against_existing_node(migrated_db):
    c = _client(migrated_db)
    cid = _new_client_id(c)
    a1 = _session(c, cid, S1, "2026-07-01")
    # session 1: nodes only (no existing targets -> reinforce call returns nothing)
    _mindmap(c, a1, _env(_S1_NODES), _env(""))
    a2 = _session(c, cid, S2, "2026-07-08")
    # session 2: the reinforce call points handle 1 at an existing node with a quote grounded in S2
    _mindmap(c, a2, _env(""), _reinf_env(1, "she must be perfect"))
    reinf = c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json()
    assert len(reinf) == 1
    assert reinf[0]["state"] == "suggested"
    assert reinf[0]["quote"] == "she must be perfect"
    assert reinf[0]["target_label"] and reinf[0]["category"] and reinf[0]["ai_reasoning"]
    assert reinf[0]["session_date"] == "2026-07-08"


def test_ungrounded_reinforce_quote_is_dropped(migrated_db):
    c = _client(migrated_db)
    cid = _new_client_id(c)
    a1 = _session(c, cid, S1, "2026-07-01")
    _mindmap(c, a1, _env(_S1_NODES), _env(""))
    a2 = _session(c, cid, S2, "2026-07-08")
    # quote NOT present verbatim in S2 -> grounding fails -> dropped, never persisted
    _mindmap(c, a2, _env(""), _reinf_env(1, "a sentence that is not in the session at all"))
    assert c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json() == []


def test_reject_remembered_same_target_quote_not_re_proposed(migrated_db):
    c = _client(migrated_db)
    cid = _new_client_id(c)
    a1 = _session(c, cid, S1, "2026-07-01")
    _mindmap(c, a1, _env(_S1_NODES), _env(""))
    a2 = _session(c, cid, S2, "2026-07-08")
    _mindmap(c, a2, _env(""), _reinf_env(1, "she must be perfect"))
    r = c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json()[0]
    assert c.patch(f"/v1/mindmap/reinforcements/{r['id']}", json={"state": "rejected"}).status_code == 200
    assert c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json() == []  # rejected hidden
    # a THIRD session proposes the SAME (target, quote) -> must NOT create a new row
    a3 = _session(c, cid, "She said she must be perfect once more.", "2026-07-15")
    _mindmap(c, a3, _env(""), _reinf_env(1, "she must be perfect"))
    assert c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json() == []
    # scope the count to this client's target node ids (session-scoped migrated_db)
    with SessionLocal() as s:
        node_ids = [uuid.UUID(n["id"]) for n in c.get(f"/v1/clients/{cid}/mindmap").json()]
        assert s.query(MindmapReinforcement).filter(
            MindmapReinforcement.target_node_id.in_(node_ids)
        ).count() == 1  # still just the one rejected row


def test_confirm_writes_grounding_and_does_not_rewrite_node(migrated_db):
    c = _client(migrated_db)
    cid = _new_client_id(c)
    a1 = _session(c, cid, S1, "2026-07-01")
    _mindmap(c, a1, _env(_S1_NODES), _env(""))
    target_before = next(n for n in c.get(f"/v1/clients/{cid}/mindmap").json()
                         if n["ai_label"] == "Must be perfect")
    a2 = _session(c, cid, S2, "2026-07-08")
    _mindmap(c, a2, _env(""), _reinf_env(1, "she must be perfect"))
    r = c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json()[0]
    assert c.patch(f"/v1/mindmap/reinforcements/{r['id']}", json={"state": "confirmed"}).status_code == 200

    after = next(n for n in c.get(f"/v1/clients/{cid}/mindmap").json() if n["id"] == target_before["id"])
    # node's asserted content unchanged
    assert after["ai_label"] == target_before["ai_label"]
    assert after["category"] == target_before["category"]
    assert after["state"] == target_before["state"]
    # but it now has a SECOND grounding from a SECOND session
    assert after["session_count"] == 2
    quotes = {g["quote"] for g in after["groundings"]}
    assert {"she must be perfect or people leave", "she must be perfect"} <= quotes
    # confirmed reinforcement leaves the suggested queue
    assert c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json() == []


def test_patch_rejects_invalid_state(migrated_db):
    c = _client(migrated_db)
    cid = _new_client_id(c)
    a1 = _session(c, cid, S1, "2026-07-01")
    _mindmap(c, a1, _env(_S1_NODES), _env(""))
    a2 = _session(c, cid, S2, "2026-07-08")
    _mindmap(c, a2, _env(""), _reinf_env(1, "she must be perfect"))
    r = c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json()[0]
    assert c.patch(f"/v1/mindmap/reinforcements/{r['id']}", json={"state": "bogus"}).status_code == 422


def test_cross_user_404(migrated_db):
    owner = _client(migrated_db)
    cid = _new_client_id(owner)
    a1 = _session(owner, cid, S1, "2026-07-01")
    _mindmap(owner, a1, _env(_S1_NODES), _env(""))
    a2 = _session(owner, cid, S2, "2026-07-08")
    _mindmap(owner, a2, _env(""), _reinf_env(1, "she must be perfect"))
    r = owner.get(f"/v1/clients/{cid}/mindmap/reinforcements").json()[0]
    intruder = _client(migrated_db)
    assert intruder.get(f"/v1/clients/{cid}/mindmap/reinforcements").status_code == 404
    assert intruder.patch(f"/v1/mindmap/reinforcements/{r['id']}", json={"state": "confirmed"}).status_code == 404


def test_reinforce_on_signed_note_does_not_repopulate_model_audit(migrated_db):
    c = _client(migrated_db)
    cid = _new_client_id(c)
    a1 = _session(c, cid, S1, "2026-07-01")
    _mindmap(c, a1, _env(_S1_NODES), _env(""))
    a2 = _session(c, cid, S2, "2026-07-08")
    with SessionLocal() as s:   # post-sign state on a2
        a = s.get(Activity, uuid.UUID(a2))
        a.status = "signed"
        a.model_audit = None
        s.commit()
    _mindmap(c, a2, _env(""), _reinf_env(1, "she must be perfect"))  # still creates the reinforcement
    assert len(c.get(f"/v1/clients/{cid}/mindmap/reinforcements").json()) == 1
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(a2)).model_audit is None  # NOT re-populated with PHI
