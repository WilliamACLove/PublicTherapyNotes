# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from authhelper import make_authed_client


def _app(migrated_db):
    return make_authed_client(migrated_db)


def test_update_profile_fields(migrated_db):
    c = _app(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "C1"}).json()["id"]
    r = c.put(f"/v1/clients/{cid}", json={"presenting_concerns": "GAD", "strengths": "insightful"})
    assert r.status_code == 200 and r.json()["presenting_concerns"] == "GAD"
    # unspecified fields untouched
    assert c.get(f"/v1/clients/{cid}").json()["strengths"] == "insightful"


def test_update_profile_partial_leaves_other_fields(migrated_db):
    c = _app(migrated_db)
    cid = c.post(
        "/v1/clients",
        json={"identifier": "C2", "name": "Original Name", "presenting_concerns": "MDD"},
    ).json()["id"]
    r = c.put(f"/v1/clients/{cid}", json={"strengths": "resilient"})
    assert r.status_code == 200
    body = r.json()
    assert body["strengths"] == "resilient"
    assert body["name"] == "Original Name"
    assert body["presenting_concerns"] == "MDD"


def test_update_profile_404_for_missing_client(migrated_db):
    c = _app(migrated_db)
    r = c.put(
        "/v1/clients/00000000-0000-0000-0000-000000000000",
        json={"strengths": "x"},
    )
    assert r.status_code == 404
