# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import respx
from authhelper import make_authed_client

from app.config import settings


def _client(migrated_db):
    return make_authed_client(migrated_db)


@respx.mock
def test_models_proxy_returns_gateway_body(migrated_db):
    body = {"providers": [
        {"provider": "local", "tier": 1, "available": True, "models": [{"id": "gemma4:12b-mlx", "size": 1}]},
        {"provider": "ollama_cloud", "tier": 3, "available": True, "models": [{"id": "glm-5.2:cloud", "size": 0}]},
    ]}
    respx.get(f"{settings.gateway_base_url}/v1/models").mock(return_value=httpx.Response(200, json=body))
    r = _client(migrated_db).get("/v1/models")
    assert r.status_code == 200
    assert r.json() == body


@respx.mock
def test_models_proxy_fail_soft_on_gateway_error(migrated_db):
    respx.get(f"{settings.gateway_base_url}/v1/models").mock(side_effect=httpx.ConnectError("refused"))
    r = _client(migrated_db).get("/v1/models")
    assert r.status_code == 200
    assert r.json() == {"providers": []}


@respx.mock
def test_models_proxy_stamps_user_scope(migrated_db):
    route = respx.get(f"{settings.gateway_base_url}/v1/models").mock(
        return_value=httpx.Response(200, json={"providers": []}))
    r = make_authed_client(migrated_db).get("/v1/models")
    assert r.status_code == 200
    assert route.calls.last.request.headers.get("X-TN-User-Scope")
