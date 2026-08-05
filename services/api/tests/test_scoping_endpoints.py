# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from authhelper import make_authed_client


def _client_and_activity(c, ident):
    cid = c.post("/v1/clients", json={"identifier": ident}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    return cid, aid


def test_list_get_put_are_owner_scoped(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    a_cid, _ = _client_and_activity(a, "SE-A")
    assert a_cid not in [x["id"] for x in b.get("/v1/clients").json()]
    assert b.get(f"/v1/clients/{a_cid}").status_code == 404
    assert b.put(f"/v1/clients/{a_cid}", json={"name": "x"}).status_code == 404
    # owner still sees it
    assert a.get(f"/v1/clients/{a_cid}").status_code == 200


def test_activity_ops_are_owner_scoped(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    a_cid, a_aid = _client_and_activity(a, "SE-B")
    assert b.get(f"/v1/activities?client_id={a_cid}").status_code == 404
    assert b.get(f"/v1/activities/{a_aid}").status_code == 404
    assert b.post(f"/v1/activities/{a_aid}/sign").status_code == 404
    assert b.post(f"/v1/activities/{a_aid}/amend").status_code == 404
    # can't create an activity under someone else's client
    assert b.post("/v1/activities", json={
        "client_id": a_cid, "type": "session_note", "format": "PIRP", "inputs": {},
    }).status_code == 404
    # owner can still operate (sign a draft -> 200)
    assert a.post(f"/v1/activities/{a_aid}/sign").status_code == 200


def test_session_source_retention_endpoints_are_owner_scoped(migrated_db):
    """The retention slice's per-note and per-client endpoints, in the RELEASE-GATING file
    (2026-07-29 review, Minor 8). Each has its own 404 test in the feature files, so coverage
    was already real; what was missing is the gate — this file is the one a reviewer reads to
    answer "is every endpoint owner-scoped?", and an endpoint absent from it is an endpoint the
    next person can add without noticing.

    Every one of these either DISCLOSES source material (the view, the roll-up) or DESTROYS it
    (the deletes) or changes what will be destroyed (the override), so a scoping miss here is a
    cross-therapist PHI leak or a cross-therapist deletion.
    """
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    a_cid, a_aid = _client_and_activity(a, "SE-D")

    assert b.get(f"/v1/activities/{a_aid}/source").status_code == 404
    assert b.put(f"/v1/activities/{a_aid}/retention",
                 json={"retain_therapist_source": False}).status_code == 404
    assert b.delete(f"/v1/activities/{a_aid}/source/therapist_source").status_code == 404
    assert b.get(f"/v1/clients/{a_cid}/source-summary").status_code == 404
    assert b.delete(f"/v1/clients/{a_cid}/source/therapist_source").status_code == 404
    assert b.post(f"/v1/clients/{a_cid}/archive").status_code == 404
    assert b.post(f"/v1/clients/{a_cid}/unarchive").status_code == 404

    # Non-vacuous: the owner can still reach every one of them, so the 404s above are scoping
    # decisions and not a misspelled path that 404s for everyone.
    assert a.get(f"/v1/activities/{a_aid}/source").status_code == 200
    assert a.put(f"/v1/activities/{a_aid}/retention",
                 json={"retain_therapist_source": True}).status_code == 200
    assert a.get(f"/v1/clients/{a_cid}/source-summary").status_code == 200
    assert a.post(f"/v1/clients/{a_cid}/archive").status_code == 200
    assert a.post(f"/v1/clients/{a_cid}/unarchive").status_code == 200
    # 2026-08-01: "My own notes" is now deletable from a draft (204, not 404) — a real route,
    # not a misspelled path that 404s for everyone.
    assert a.delete(f"/v1/activities/{a_aid}/source/therapist_source").status_code == 204
    assert a.delete(f"/v1/clients/{a_cid}/source/therapist_source").status_code == 204
    # ...and B's own data is untouched by any of it.
    assert b.get("/v1/clients").status_code == 200


def test_safety_feedback_report_and_export_scoped(migrated_db):
    a = make_authed_client(migrated_db)
    b = make_authed_client(migrated_db)
    _a_cid, a_aid = _client_and_activity(a, "SE-C")
    # B cannot report feedback on A's activity
    assert b.post(f"/v1/activities/{a_aid}/safety/feedback",
                  json={"kind": "under_call", "span_text": "x"}).status_code == 404
    # A reports; export is owner-scoped
    a.post(f"/v1/activities/{a_aid}/safety/feedback",
           json={"kind": "under_call", "span_text": "A-missed-canary"})
    assert all(r["span_text"] != "A-missed-canary" for r in b.get("/v1/safety/feedback").json())
    assert any(r["span_text"] == "A-missed-canary" for r in a.get("/v1/safety/feedback").json())
