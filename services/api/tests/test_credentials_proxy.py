# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import respx
from authhelper import make_authed_client

from app.config import settings


def _client(migrated_db):
    return make_authed_client(migrated_db)


@respx.mock
def test_post_credentials_forwards_verbatim_to_gateway(migrated_db):
    route = respx.post(f"{settings.gateway_base_url}/v1/credentials").mock(
        return_value=httpx.Response(200, json={"provider": "anthropic", "status": "set"}))
    r = _client(migrated_db).post("/v1/credentials", json={"provider": "anthropic", "key": "sk-byok"})
    assert r.status_code == 200
    import json as _json
    sent = _json.loads(route.calls.last.request.content.decode())
    assert sent == {"provider": "anthropic", "key": "sk-byok"}


@respx.mock
def test_delete_credentials_forwards(migrated_db):
    route = respx.delete(f"{settings.gateway_base_url}/v1/credentials/anthropic").mock(
        return_value=httpx.Response(200, json={"provider": "anthropic", "status": "cleared"}))
    r = _client(migrated_db).delete("/v1/credentials/anthropic")
    assert r.status_code == 200
    assert route.called


def test_no_get_credentials_route(migrated_db):
    # keys are write-only end to end; a GET must not exist.
    assert _client(migrated_db).get("/v1/credentials").status_code == 405


@respx.mock
def test_gateway_error_surfaces_502(migrated_db):
    respx.post(f"{settings.gateway_base_url}/v1/credentials").mock(side_effect=httpx.ConnectError("x"))
    r = _client(migrated_db).post("/v1/credentials", json={"provider": "anthropic", "key": "sk"})
    assert r.status_code == 502


@respx.mock
def test_post_credentials_stamps_user_scope(migrated_db):
    route = respx.post(f"{settings.gateway_base_url}/v1/credentials").mock(
        return_value=httpx.Response(200, json={"provider": "anthropic", "status": "set"}))
    r = _client(migrated_db).post("/v1/credentials", json={"provider": "anthropic", "key": "sk"})
    assert r.status_code == 200
    scope = route.calls.last.request.headers.get("X-TN-User-Scope")
    assert scope                                   # a real UUID string was stamped
    import uuid
    uuid.UUID(scope)                               # parses -> it is the user's id, not a provider


@respx.mock
def test_delete_credentials_stamps_user_scope(migrated_db):
    route = respx.delete(f"{settings.gateway_base_url}/v1/credentials/anthropic").mock(
        return_value=httpx.Response(200, json={"provider": "anthropic", "status": "cleared"}))
    _client(migrated_db).delete("/v1/credentials/anthropic")
    assert route.calls.last.request.headers.get("X-TN-User-Scope")
