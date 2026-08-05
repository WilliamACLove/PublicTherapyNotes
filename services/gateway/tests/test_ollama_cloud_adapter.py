# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import pytest
import respx

from app.config import settings
from app.providers.ollama_cloud import OllamaCloudAdapter


@pytest.fixture
def anyio_backend():
    # Matches the gateway's established async-test convention (see tests/test_ollama.py).
    return "asyncio"


@pytest.mark.anyio
@respx.mock
async def test_adapter_streams_and_sends_bearer_and_model(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    monkeypatch.setattr(settings, "ollama_cloud_model", "gpt-oss:120b-cloud")
    ndjson = '{"response":"Hello "}\n{"response":"there"}\n{"done":true}\n'
    route = respx.post(f"{settings.ollama_cloud_base_url}/api/generate").mock(
        return_value=httpx.Response(200, text=ndjson)
    )
    out = [c async for c in OllamaCloudAdapter().stream("MASKED PROMPT", model="gpt-oss:120b-cloud")]
    assert "".join(out) == "Hello there"
    sent = route.calls.last.request
    assert sent.headers["authorization"] == "Bearer sk-test"
    body = sent.content.decode()
    assert "gpt-oss:120b-cloud" in body and "MASKED PROMPT" in body


@pytest.mark.anyio
@respx.mock
async def test_adapter_skips_malformed_ndjson_line(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    ndjson = '{"response":"Hello "}\nNOT JSON\n{"response":"there"}\n{"done":true}\n'
    respx.post(f"{settings.ollama_cloud_base_url}/api/generate").mock(
        return_value=httpx.Response(200, text=ndjson)
    )
    out = [c async for c in OllamaCloudAdapter().stream("x", model="test-model")]
    assert "".join(out) == "Hello there"


@pytest.mark.anyio
@respx.mock
async def test_adapter_skips_non_dict_json_line(monkeypatch):
    # A line that is valid JSON but not a dict (e.g. a bare scalar) must be skipped, not
    # crash the stream with AttributeError from obj.get(...) on a non-dict.
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    ndjson = '42\n{"response":"ok","done":true}\n'
    respx.post(f"{settings.ollama_cloud_base_url}/api/generate").mock(
        return_value=httpx.Response(200, text=ndjson)
    )
    out = [c async for c in OllamaCloudAdapter().stream("x", model="test-model")]
    assert "".join(out) == "ok"


@pytest.mark.anyio
@respx.mock
async def test_adapter_raises_on_http_error(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    respx.post(f"{settings.ollama_cloud_base_url}/api/generate").mock(
        return_value=httpx.Response(500, text="boom")
    )
    with pytest.raises(httpx.HTTPStatusError):
        [c async for c in OllamaCloudAdapter().stream("x", model="test-model")]


@pytest.mark.anyio
@respx.mock
async def test_adapter_uses_per_request_model_over_config(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    monkeypatch.setattr(settings, "ollama_cloud_model", "config-default:cloud")
    ndjson = '{"response":"hi","done":true}\n'
    route = respx.post(f"{settings.ollama_cloud_base_url}/api/generate").mock(
        return_value=httpx.Response(200, text=ndjson)
    )
    _ = [c async for c in OllamaCloudAdapter().stream("MASKED", model="gpt-oss:120b-cloud")]
    body = route.calls.last.request.content.decode()
    assert "gpt-oss:120b-cloud" in body
    assert "config-default:cloud" not in body
