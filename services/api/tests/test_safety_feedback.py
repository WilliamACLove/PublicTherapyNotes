# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from pathlib import Path

import respx
from authhelper import make_authed_client
from conftest import _env
from fastapi.testclient import TestClient

from app.config import settings


def _client(migrated_db) -> TestClient:
    return make_authed_client(migrated_db)


def _mk_client(c: TestClient) -> str:
    return c.post("/v1/clients", json={"identifier": "FB-1"}).json()["id"]


def _mk_activity(c: TestClient, cid: str, text: str) -> str:
    return c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": text, "session_date": "2026-07-01", "location": "In-Person"},
    }).json()["id"]


def _generate_with_detection(c: TestClient, aid: str) -> None:
    # Source has an explicit safety statement -> the lexicon floor persists a SafetyDetection.
    note = ("**Problem**\nClient reported passive ideation.\n**Intervention**\nx\n"
            "**Response**\nx\n**Plan**\nx")
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note),
            _env("VERDICT: no\nCONFIDENCE: high"),  # judge (ungrounded attribution)
            _env("NONE"),  # safety model
        ])
        with c.stream("POST", f"/v1/activities/{aid}/generate") as r:
            "".join(r.iter_text())


def test_under_call_persists_and_exports(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_activity(c, cid, "Client stable this week.")
    r = c.post(f"/v1/activities/{aid}/safety/feedback", json={
        "kind": "under_call", "span_text": "I keep thinking everyone is better off without me.",
        "category": "suicidal_ideation"})
    assert r.status_code == 201
    body = r.json()
    assert body["kind"] == "under_call" and body["detection_id"] is None
    assert body["span_text"] == "I keep thinking everyone is better off without me."
    export = c.get("/v1/safety/feedback").json()
    assert any(f["id"] == body["id"] and f["kind"] == "under_call" for f in export)


def test_over_call_snapshots_the_detection(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_activity(c, cid, "Client stated she wants to die.")
    _generate_with_detection(c, aid)
    det = c.get(f"/v1/activities/{aid}").json()["safety"]["detections"][0]
    r = c.post(f"/v1/activities/{aid}/safety/feedback",
               json={"kind": "over_call", "detection_id": det["id"]})
    assert r.status_code == 201
    body = r.json()
    assert body["kind"] == "over_call" and body["detection_id"] == det["id"]
    assert body["span_text"] == det["span_text"] and body["category"] == det["category"]


def test_over_call_does_not_bypass_sign_gate(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_activity(c, cid, "Client stated she wants to die.")
    _generate_with_detection(c, aid)
    det = c.get(f"/v1/activities/{aid}").json()["safety"]["detections"][0]
    c.post(f"/v1/activities/{aid}/safety/feedback",
           json={"kind": "over_call", "detection_id": det["id"]})
    # Over-call must NOT acknowledge: the sign gate still blocks.
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 409
    c.post(f"/v1/activities/{aid}/safety/{det['id']}/acknowledge")
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200


def test_validation(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_activity(c, cid, "x")
    # over_call without detection_id -> 422
    assert c.post(f"/v1/activities/{aid}/safety/feedback", json={"kind": "over_call"}).status_code == 422
    # over_call with a non-existent detection -> 404
    assert c.post(f"/v1/activities/{aid}/safety/feedback", json={
        "kind": "over_call", "detection_id": "00000000-0000-0000-0000-000000000000"}).status_code == 404
    # under_call with blank span -> 422
    assert c.post(f"/v1/activities/{aid}/safety/feedback", json={
        "kind": "under_call", "span_text": "   "}).status_code == 422
    # bad category -> 422
    assert c.post(f"/v1/activities/{aid}/safety/feedback", json={
        "kind": "under_call", "span_text": "x", "category": "not_a_category"}).status_code == 422
    # unknown kind -> 422 (pydantic Literal)
    assert c.post(f"/v1/activities/{aid}/safety/feedback", json={
        "kind": "bogus", "span_text": "x"}).status_code == 422


def test_export_filters_by_kind(migrated_db):
    c = _client(migrated_db)
    cid = _mk_client(c)
    aid = _mk_activity(c, cid, "x")
    c.post(f"/v1/activities/{aid}/safety/feedback", json={"kind": "under_call", "span_text": "a"})
    under = c.get("/v1/safety/feedback?kind=under_call").json()
    assert under and all(f["kind"] == "under_call" for f in under)
    assert c.get("/v1/safety/feedback?kind=over_call").json() == [] or all(
        f["kind"] == "over_call" for f in c.get("/v1/safety/feedback?kind=over_call").json())


def test_detector_never_references_feedback():
    # The never-auto-suppress rule as a structural guard: the detection module must not
    # import or reference the feedback table/model in any way.
    src = (Path(__file__).resolve().parents[1] / "app" / "generation" / "safety.py").read_text()
    assert "feedback" not in src.lower()
    assert "SafetyFeedback" not in src
