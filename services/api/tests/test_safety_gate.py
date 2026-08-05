# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings


def _client(migrated_db):
    return make_authed_client(migrated_db)


def _seed_activity_with_safety(c, cid):
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client stated she wants to die.", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = "**Problem**\nx\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note), _env("NONE")])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())
    return a["id"]


def test_sign_blocked_until_safety_acknowledged(migrated_db):
    c = _client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "S1", "name": "T"}).json()["id"]
    aid = _seed_activity_with_safety(c, cid)

    blocked = c.post(f"/v1/activities/{aid}/sign")
    assert blocked.status_code == 409 and "safety" in blocked.json()["detail"].lower()

    got = c.get(f"/v1/activities/{aid}").json()
    assert got["safety"]["receipt_state"] == "needs-review"
    for det in got["safety"]["detections"]:
        assert c.post(f"/v1/activities/{aid}/safety/{det['id']}/acknowledge").status_code == 200

    ok = c.post(f"/v1/activities/{aid}/sign")
    assert ok.status_code == 200 and ok.json()["status"] == "signed"


def test_incomplete_scan_blocks_sign_until_review_acknowledged(migrated_db):
    c = _client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "S3", "name": "T"}).json()["id"]
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "We reviewed sleep hygiene and a thought record.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = "**Problem**\nx\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note),
            httpx.Response(500, text="safety model down"),  # safety pass fails -> model_unavailable
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())
    # benign input => no lexicon rows, but the scan is incomplete
    got = c.get(f"/v1/activities/{a['id']}").json()
    assert got["safety"]["receipt_state"] == "incomplete"
    blocked = c.post(f"/v1/activities/{a['id']}/sign")
    assert blocked.status_code == 409 and "incomplete" in blocked.json()["detail"].lower()
    assert c.post(f"/v1/activities/{a['id']}/safety/acknowledge-review").status_code == 200
    ok = c.post(f"/v1/activities/{a['id']}/sign")
    assert ok.status_code == 200 and ok.json()["status"] == "signed"


def test_incomplete_scan_with_lexicon_detections_is_not_a_dead_end(migrated_db):
    # The exact dead-end the whole-branch review flagged: the deterministic lexicon floor
    # DOES catch something (so `receipt_state` resolves off the rows, never bare
    # `'incomplete'`), but the model pass still failed. Acknowledging every detection must
    # NOT be enough to sign — `scan_incomplete` has to independently gate the sign endpoint
    # and surface the review-acknowledge affordance, or the note becomes permanently
    # unsignable through the UI.
    c = _client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "S4", "name": "T"}).json()["id"]
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client said she wants to die.",
                   "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = "**Problem**\nx\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note),
            httpx.Response(500, text="safety model down"),  # safety pass fails -> model_unavailable
        ])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())

    got = c.get(f"/v1/activities/{a['id']}").json()
    # Lexicon still floors it: at least one detection, and the scan is independently flagged
    # incomplete regardless of what `receipt_state` resolves to from the rows.
    assert got["safety"]["scan_incomplete"] is True
    assert len(got["safety"]["detections"]) >= 1

    for det in got["safety"]["detections"]:
        assert c.post(f"/v1/activities/{a['id']}/safety/{det['id']}/acknowledge").status_code == 200

    # All detections acknowledged, but the scan itself never finished — sign must still 409
    # with "incomplete" (not silently unblocked just because every row was acked).
    still_blocked = c.post(f"/v1/activities/{a['id']}/sign")
    assert still_blocked.status_code == 409
    assert "incomplete" in still_blocked.json()["detail"].lower()

    got2 = c.get(f"/v1/activities/{a['id']}").json()
    assert got2["safety"]["scan_incomplete"] is True

    assert c.post(f"/v1/activities/{a['id']}/safety/acknowledge-review").status_code == 200

    ok = c.post(f"/v1/activities/{a['id']}/sign")
    assert ok.status_code == 200 and ok.json()["status"] == "signed"


def test_sign_unaffected_when_no_safety_content(migrated_db):
    c = _client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "S2", "name": "T"}).json()["id"]
    a = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "We reviewed sleep hygiene.", "session_date": "2026-07-01", "location": "In-Person"},
    }).json()
    note = "**Problem**\nx\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"), _env("e"),
            _env(note), _env("NONE")])
        with c.stream("POST", f"/v1/activities/{a['id']}/generate") as r:
            "".join(r.iter_text())
    assert c.post(f"/v1/activities/{a['id']}/sign").status_code == 200
