# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from authhelper import make_authed_client


def _app(migrated_db):
    return make_authed_client(migrated_db)


def test_create_and_get_client(migrated_db):
    c = _app(migrated_db)
    payload = {"identifier": "C-001", "name": "Test Client", "presenting_concerns": "anxiety"}
    r = c.post("/v1/clients", json=payload)
    assert r.status_code == 201
    cid = r.json()["id"]
    got = c.get(f"/v1/clients/{cid}")
    assert got.status_code == 200
    assert got.json()["identifier"] == "C-001"
    assert got.json()["presenting_concerns"] == "anxiety"


def test_list_clients(migrated_db):
    c = _app(migrated_db)
    c.post("/v1/clients", json={"identifier": "C-100"})
    assert any(x["identifier"] == "C-100" for x in c.get("/v1/clients").json())


def test_new_client_defaults_to_narrative5(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "FW1", "name": "T"}).json()["id"]
    assert c.get(f"/v1/clients/{cid}").json()["mindmap_framework"] == "narrative5"


def test_set_framework_valid_then_read_back(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "FW2", "name": "T"}).json()["id"]
    r = c.put(f"/v1/clients/{cid}/mindmap-framework", json={"framework": "cbt"})
    assert r.status_code == 200 and r.json()["mindmap_framework"] == "cbt"
    assert c.get(f"/v1/clients/{cid}").json()["mindmap_framework"] == "cbt"


def test_set_framework_invalid_id_422(migrated_db):
    c = make_authed_client(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "FW3", "name": "T"}).json()["id"]
    assert c.put(f"/v1/clients/{cid}/mindmap-framework", json={"framework": "act"}).status_code == 422


def test_set_framework_cross_user_404(migrated_db):
    owner = make_authed_client(migrated_db)
    cid = owner.post("/v1/clients", json={"identifier": "FW4", "name": "T"}).json()["id"]
    intruder = make_authed_client(migrated_db)
    assert intruder.put(f"/v1/clients/{cid}/mindmap-framework", json={"framework": "cbt"}).status_code == 404
