# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from authhelper import make_authed_client


def _app(migrated_db):
    return make_authed_client(migrated_db)


def test_health_ok(migrated_db):
    r = _app(migrated_db).get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "api"}
