# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import pytest
import respx

from app.config import settings
from app.credentials import store as _cred_store
from app.discovery import list_models


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _default_anthropic_off(monkeypatch):
    # The gitignored services/gateway/.env makes settings.anthropic_api_key truthy in-process.
    # Default it OFF for every test so the Ollama-focused tests make no (respx-blocked) Anthropic
    # call; the Anthropic-specific tests below re-set it explicitly.
    monkeypatch.setattr(settings, "anthropic_api_key", None)


_TAGS = {"models": [
    {"name": "gemma4:12b-mlx", "size": 10_000_000_000},
    {"name": "qwen3.5:4b-nvfp4", "size": 3_000_000_000},
    {"name": "nomic-embed-text:latest", "size": 500_000_000},   # embedding -> dropped
    {"name": "glm-5.2:cloud", "size": 0},
    {"name": "qwen3.5:397b-cloud", "size": 0},                  # hyphen -cloud form
]}

_ANTHROPIC_CATALOG = {"data": [
    {"type": "model", "id": "claude-opus-4-8", "display_name": "Claude Opus 4.8"},
    {"type": "model", "id": "claude-sonnet-5", "display_name": "Claude Sonnet 5"},
    {"type": "model", "id": "claude-haiku-4-5-20251001", "display_name": "Claude Haiku 4.5"},
], "has_more": False}


@pytest.mark.anyio
@respx.mock
async def test_splits_local_and_cloud_and_drops_embeddings(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    out = await list_models()
    groups = {g["provider"]: g for g in out["providers"]}
    assert [g["provider"] for g in out["providers"]] == ["local", "ollama_cloud", "anthropic"]
    assert {m["id"] for m in groups["local"]["models"]} == {"gemma4:12b-mlx", "qwen3.5:4b-nvfp4"}
    assert {m["id"] for m in groups["ollama_cloud"]["models"]} == {"glm-5.2:cloud", "qwen3.5:397b-cloud"}
    assert groups["local"]["tier"] == 1 and groups["local"]["available"] is True
    assert groups["ollama_cloud"]["tier"] == 3 and groups["ollama_cloud"]["available"] is True
    assert groups["anthropic"]["available"] is False and groups["anthropic"]["models"] == []
    assert all("embed" not in m["id"] for g in out["providers"] for m in g["models"])


@pytest.mark.anyio
@respx.mock
async def test_cloud_unavailable_without_key_but_still_listed(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", None)
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    groups = {g["provider"]: g for g in (await list_models())["providers"]}
    assert groups["ollama_cloud"]["available"] is False
    assert {m["id"] for m in groups["ollama_cloud"]["models"]} == {"glm-5.2:cloud", "qwen3.5:397b-cloud"}


@pytest.mark.anyio
@respx.mock
async def test_daemon_unreachable_is_fail_soft(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(side_effect=httpx.ConnectError("refused"))
    out = await list_models()
    groups = {g["provider"]: g for g in out["providers"]}
    assert groups["local"]["models"] == [] and groups["ollama_cloud"]["models"] == []
    assert groups["local"]["available"] is True  # structure intact, just empty


@pytest.mark.anyio
@respx.mock
async def test_non_dict_json_body_is_fail_soft(monkeypatch):
    # A valid-but-non-dict JSON body (e.g. a bare list) must not raise -> empty groups, 200.
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=["oops"]))
    out = await list_models()
    groups = {g["provider"]: g for g in out["providers"]}
    assert groups["local"]["models"] == [] and groups["ollama_cloud"]["models"] == []


@pytest.mark.anyio
@respx.mock
async def test_anthropic_group_from_live_catalog_with_key(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    route = respx.get(f"{settings.anthropic_base_url}/v1/models").mock(
        return_value=httpx.Response(200, json=_ANTHROPIC_CATALOG))
    out = await list_models()
    groups = {g["provider"]: g for g in out["providers"]}
    a = groups["anthropic"]
    assert a["tier"] == 4 and a["available"] is True
    # Pure pass-through: all catalog models, in the API's returned order, id + display_name.
    assert [m["id"] for m in a["models"]] == ["claude-opus-4-8", "claude-sonnet-5", "claude-haiku-4-5-20251001"]
    assert a["models"][0] == {"id": "claude-opus-4-8", "display_name": "Claude Opus 4.8"}
    sent = route.calls.last.request
    assert sent.headers["x-api-key"] == "sk-ant-test"
    assert sent.headers["anthropic-version"] == settings.anthropic_version


@pytest.mark.anyio
@respx.mock
async def test_anthropic_group_no_key_makes_no_call(monkeypatch):
    # autouse fixture already set anthropic_api_key = None.
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    route = respx.get(f"{settings.anthropic_base_url}/v1/models").mock(
        return_value=httpx.Response(200, json=_ANTHROPIC_CATALOG))
    groups = {g["provider"]: g for g in (await list_models())["providers"]}
    a = groups["anthropic"]
    assert a["available"] is False and a["models"] == [] and a["tier"] == 4
    assert route.called is False   # localhost-only: no network call when keyless


@pytest.mark.anyio
@respx.mock
async def test_anthropic_error_and_non_dict_body_are_fail_soft(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    respx.get(f"{settings.anthropic_base_url}/v1/models").mock(return_value=httpx.Response(500, text="boom"))
    groups = {g["provider"]: g for g in (await list_models())["providers"]}
    assert groups["anthropic"]["models"] == [] and groups["anthropic"]["available"] is True
    # local/cloud unaffected by the Anthropic failure
    assert {m["id"] for m in groups["local"]["models"]} == {"gemma4:12b-mlx", "qwen3.5:4b-nvfp4"}


@pytest.mark.anyio
@respx.mock
async def test_anthropic_non_dict_body_is_fail_soft(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    respx.get(f"{settings.anthropic_base_url}/v1/models").mock(return_value=httpx.Response(200, json=["oops"]))
    groups = {g["provider"]: g for g in (await list_models())["providers"]}
    assert groups["anthropic"]["models"] == []


@pytest.mark.anyio
@respx.mock
async def test_anthropic_entries_missing_id_or_display_name(monkeypatch):
    # An id-less entry must be skipped; a display_name-less entry must fall back to its id.
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    catalog = {"data": [
        {"type": "model", "id": "claude-opus-4-8", "display_name": "Claude Opus 4.8"},
        {"type": "model", "display_name": "No ID — should be skipped"},   # no id -> skipped
        {"type": "model", "id": "claude-mystery-9"},                       # no display_name -> falls back to id
    ], "has_more": False}
    respx.get(f"{settings.anthropic_base_url}/v1/models").mock(return_value=httpx.Response(200, json=catalog))
    groups = {g["provider"]: g for g in (await list_models())["providers"]}
    a = groups["anthropic"]
    assert [m["id"] for m in a["models"]] == ["claude-opus-4-8", "claude-mystery-9"]
    mystery = next(m for m in a["models"] if m["id"] == "claude-mystery-9")
    assert mystery["display_name"] == "claude-mystery-9"


@pytest.mark.anyio
@respx.mock
async def test_anthropic_available_and_key_source_byok_from_store(monkeypatch):
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    respx.get(f"{settings.anthropic_base_url}/v1/models").mock(
        return_value=httpx.Response(200, json=_ANTHROPIC_CATALOG))
    _cred_store.set("", "anthropic", "sk-byok")
    try:
        groups = {g["provider"]: g for g in (await list_models())["providers"]}
        assert groups["anthropic"]["available"] is True
        assert groups["anthropic"]["key_source"] == "byok"
    finally:
        _cred_store.clear("", "anthropic")


@pytest.mark.anyio
@respx.mock
async def test_key_source_deployment_and_none(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-env")   # override the autouse-off
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    respx.get(f"{settings.anthropic_base_url}/v1/models").mock(
        return_value=httpx.Response(200, json=_ANTHROPIC_CATALOG))
    groups = {g["provider"]: g for g in (await list_models())["providers"]}
    assert groups["anthropic"]["key_source"] == "deployment"
    assert groups["local"]["key_source"] == "none"                 # local: no key concept


@pytest.mark.anyio
@respx.mock
async def test_credential_persistence_flag_reflects_master_key(monkeypatch):
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    monkeypatch.setattr(settings, "gateway_encryption_key", None)
    assert (await list_models())["credential_persistence"] is False
    monkeypatch.setattr(settings, "gateway_encryption_key", "some-master-key")
    assert (await list_models())["credential_persistence"] is True


@pytest.mark.anyio
@respx.mock
async def test_list_models_key_source_is_per_scope(monkeypatch):
    # autouse fixture already defaults settings.anthropic_api_key to None.
    monkeypatch.setattr(settings, "ollama_cloud_api_key", None)
    respx.get(f"{settings.ollama_base_url}/api/tags").mock(return_value=httpx.Response(200, json=_TAGS))
    # Avoid a real anthropic catalog HTTP call: stub _anthropic_models to []; we only
    # assert the key_source/available flags reflect the scope.
    monkeypatch.setattr("app.discovery._anthropic_models", lambda scope="": _empty())
    _cred_store.set("userA", "anthropic", "sk-a")
    try:
        out_a = await list_models("userA")
        out_b = await list_models("userB")
    finally:
        _cred_store.clear("userA", "anthropic")

    def _prov(out, name):
        return next(p for p in out["providers"] if p["provider"] == name)

    assert _prov(out_a, "anthropic")["key_source"] == "byok"
    assert _prov(out_a, "anthropic")["available"] is True
    assert _prov(out_b, "anthropic")["key_source"] == "none"
    assert _prov(out_b, "anthropic")["available"] is False


async def _empty():
    return []
