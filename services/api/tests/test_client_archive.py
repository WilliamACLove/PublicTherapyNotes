# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Archive hides a client from the working list. It destroys nothing.

`activity.client_id` is ondelete=CASCADE from `client`, so a hard client delete would
cascade-destroy every signed note — routing around a guarantee delete_activity enforces one
note at a time. There is no hard delete; these tests hold that line.
"""
import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import Activity


def _client(c, ident=None):
    return c.post("/v1/clients", json={
        "identifier": ident or f"ARCH-{uuid.uuid4().hex[:6]}"
    }).json()["id"]


def _signed_note(c, cid):
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "capture"},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed body."
        s.add(a)
        s.commit()
    c.post(f"/v1/activities/{aid}/sign")
    return aid


def test_a_new_client_is_not_archived(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client(c)
    assert c.get(f"/v1/clients/{cid}").json()["archived_at"] is None


def test_archiving_removes_the_client_from_the_default_list(migrated_db):
    c = make_authed_client(migrated_db)
    keep, hide = _client(c), _client(c)
    assert c.post(f"/v1/clients/{hide}/archive").status_code == 200

    ids = [x["id"] for x in c.get("/v1/clients").json()]
    assert keep in ids
    assert hide not in ids


def test_an_archived_client_is_listed_on_request(migrated_db):
    c = make_authed_client(migrated_db)
    hide = _client(c)
    c.post(f"/v1/clients/{hide}/archive")
    ids = [x["id"] for x in c.get("/v1/clients?include_archived=true").json()]
    assert hide in ids


def test_an_archived_clients_signed_notes_are_intact_and_retrievable(migrated_db):
    """Archive is a tidy-up. Bundling destruction into a tidy-up is how 'delete' starts
    meaning two things."""
    c = make_authed_client(migrated_db)
    cid = _client(c)
    aid = _signed_note(c, cid)
    c.post(f"/v1/clients/{cid}/archive")

    assert c.get(f"/v1/clients/{cid}").status_code == 200
    note = c.get(f"/v1/activities/{aid}").json()
    assert note["status"] == "signed"
    assert note["final_content"] == "Signed body."
    assert len(c.get(f"/v1/activities?client_id={cid}").json()) == 1


def test_archiving_keeps_retained_source_material(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    aid = _signed_note(c, cid)
    c.post(f"/v1/clients/{cid}/archive")
    assert c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["present"] is True


def test_unarchiving_restores_the_client_to_the_list(migrated_db):
    c = make_authed_client(migrated_db)
    cid = _client(c)
    c.post(f"/v1/clients/{cid}/archive")
    assert c.post(f"/v1/clients/{cid}/unarchive").status_code == 200
    assert c.get(f"/v1/clients/{cid}").json()["archived_at"] is None
    assert cid in [x["id"] for x in c.get("/v1/clients").json()]


def test_there_is_no_hard_delete_for_a_client(migrated_db):
    """A naive DELETE would cascade-destroy every signed note. Its absence is load-bearing.

    Asserts on the ROUTING TABLE, not on a status code (2026-07-29 review, Minor 10): a status
    check of `in (404, 405)` is satisfied by a real DELETE route that happens to 404 for an
    unrelated reason (a scoping miss, a not-found id, a future soft-delete guard), so it would
    stop guarding this hole the moment someone added one. What must stay true is that no DELETE
    method is registered on the client resource at all.
    """
    from app.main import app

    def walk(routes):
        """`app.routes` holds included-router WRAPPERS, not a flat list of endpoints — each one
        keeps its real router on `original_router`. Recurse through both so the set below is
        every registered path/method, not just the handful mounted directly on the app."""
        for route in routes:
            yield route
            included = getattr(route, "original_router", None)
            if included is not None:
                yield from walk(getattr(included, "routes", ()) or ())
            yield from walk(getattr(route, "routes", ()) or ())

    registered = {
        (route.path, method)
        for route in walk(app.routes)
        for method in getattr(route, "methods", None) or ()
        if getattr(route, "path", None)
    }
    # Non-vacuous: the same inspection must SEE the delete routes that do exist, or it proves
    # nothing about the one that doesn't.
    assert ("/v1/clients/{client_id}/source/{kind}", "DELETE") in registered
    assert ("/v1/activities/{activity_id}", "DELETE") in registered
    assert ("/v1/clients/{client_id}", "DELETE") not in registered, (
        "a DELETE on a client would cascade-destroy every signed note it owns"
    )


def test_archive_is_owner_scoped(migrated_db):
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    cid = _client(a_client)
    assert b_client.post(f"/v1/clients/{cid}/archive").status_code == 404
    assert a_client.get(f"/v1/clients/{cid}").json()["archived_at"] is None


def test_unarchive_is_owner_scoped(migrated_db):
    """The other half of the pair (2026-07-29 review, Minor 9): un-hiding another therapist's
    client is as much a cross-user reach as hiding it."""
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    cid = _client(a_client)
    assert a_client.post(f"/v1/clients/{cid}/archive").status_code == 200
    assert b_client.post(f"/v1/clients/{cid}/unarchive").status_code == 404
    assert a_client.get(f"/v1/clients/{cid}").json()["archived_at"] is not None


def test_another_users_archived_client_never_appears(migrated_db):
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    cid = _client(a_client)
    a_client.post(f"/v1/clients/{cid}/archive")
    assert cid not in [x["id"] for x in b_client.get("/v1/clients?include_archived=true").json()]
