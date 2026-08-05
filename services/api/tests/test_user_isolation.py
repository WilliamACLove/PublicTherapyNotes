# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Cross-user isolation release gate (multi-user LAN sub-project B). Two users; user B
must not see or touch user A's client/activity/safety by ANY path. A regression here is
release-blocking. /generate is intentionally NOT exercised (it needs a live gateway);
sign/amend/get/feedback cover the scoping seam on every by-activity op."""

from authhelper import make_authed_client


def _seed_owned(c, ident):
    cid = c.post("/v1/clients", json={"identifier": ident}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    return cid, aid


def test_user_b_cannot_reach_user_a_data(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    a_cid, a_aid = _seed_owned(a, "ISO-A")

    # list excludes; client get/put 404
    assert a_cid not in [x["id"] for x in b.get("/v1/clients").json()]
    assert b.get(f"/v1/clients/{a_cid}").status_code == 404
    assert b.put(f"/v1/clients/{a_cid}", json={"name": "x"}).status_code == 404

    # activity list-by-client + every by-activity op 404
    assert b.get(f"/v1/activities?client_id={a_cid}").status_code == 404
    assert b.get(f"/v1/activities/{a_aid}").status_code == 404
    assert b.post(f"/v1/activities/{a_aid}/sign").status_code == 404
    assert b.post(f"/v1/activities/{a_aid}/amend").status_code == 404
    assert b.post(f"/v1/activities/{a_aid}/safety/acknowledge-review").status_code == 404
    assert b.put(f"/v1/activities/{a_aid}", json={"final_content": "x"}).status_code == 404

    # can't create under A's client; can't report feedback on A's activity
    assert b.post("/v1/activities", json={
        "client_id": a_cid, "type": "session_note", "format": "PIRP", "inputs": {},
    }).status_code == 404
    assert b.post(f"/v1/activities/{a_aid}/safety/feedback",
                  json={"kind": "under_call", "span_text": "x"}).status_code == 404


def test_positive_control_b_can_reach_own_data(migrated_db):
    b = make_authed_client(migrated_db)
    b_cid, b_aid = _seed_owned(b, "ISO-B")
    assert b.get(f"/v1/clients/{b_cid}").status_code == 200
    assert b.get(f"/v1/activities/{b_aid}").status_code == 200
    assert b.get(f"/v1/activities?client_id={b_cid}").status_code == 200
    assert b.post(f"/v1/activities/{b_aid}/sign").status_code == 200


def test_safety_feedback_export_isolated(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    _, a_aid = _seed_owned(a, "ISO-FB")
    a.post(f"/v1/activities/{a_aid}/safety/feedback",
           json={"kind": "under_call", "span_text": "A-only-canary"})
    assert all(r["span_text"] != "A-only-canary" for r in b.get("/v1/safety/feedback").json())
    assert any(r["span_text"] == "A-only-canary" for r in a.get("/v1/safety/feedback").json())
