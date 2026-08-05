# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import pytest
import respx

from app.config import settings
from app.providers.anthropic import AnthropicAdapter, AnthropicRefusalError
from app.providers.registry import select_adapter


@pytest.fixture
def anyio_backend():
    # Matches the gateway's established async-test convention (see tests/test_ollama.py).
    return "asyncio"


# A real captured SSE stream shape (see spec §2): message_start -> content_block_start ->
# ping -> content_block_delta(text_delta) x2 -> content_block_stop -> message_delta -> message_stop.
_SSE_OK = (
    "event: message_start\n"
    'data: {"type":"message_start","message":{"model":"claude-opus-4-8"}}\n'
    "\n"
    "event: content_block_start\n"
    'data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n'
    "\n"
    "event: ping\n"
    'data: {"type": "ping"}\n'
    "\n"
    "event: content_block_delta\n"
    'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hello "}}\n'
    "\n"
    "event: content_block_delta\n"
    'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"there"}}\n'
    "\n"
    "event: content_block_stop\n"
    'data: {"type":"content_block_stop","index":0}\n'
    "\n"
    "event: message_delta\n"
    'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}\n'
    "\n"
    "event: message_stop\n"
    'data: {"type":"message_stop"}\n'
    "\n"
)


@pytest.mark.anyio
@respx.mock
async def test_adapter_streams_text_and_sends_headers_and_body(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    monkeypatch.setattr(settings, "anthropic_max_tokens", 512)
    route = respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(
        return_value=httpx.Response(200, text=_SSE_OK)
    )
    out = [c async for c in AnthropicAdapter().stream("MASKED PROMPT", model="claude-opus-4-8")]
    assert "".join(out) == "Hello there"   # ping + non-delta events ignored
    sent = route.calls.last.request
    assert sent.headers["x-api-key"] == "sk-ant-test"
    assert sent.headers["anthropic-version"] == settings.anthropic_version
    assert "authorization" not in sent.headers   # x-api-key, NOT Bearer
    body = sent.content.decode()
    assert '"model":"claude-opus-4-8"' in body.replace(" ", "")
    assert '"max_tokens":512' in body.replace(" ", "")
    assert '"stream":true' in body.replace(" ", "")
    assert "MASKED PROMPT" in body   # inside messages[].content


@pytest.mark.anyio
@respx.mock
async def test_adapter_skips_malformed_sse_line(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    sse = (
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hi"}}\n'
        "data: NOT JSON\n"
        'data: {"type":"message_stop"}\n'
    )
    respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(
        return_value=httpx.Response(200, text=sse)
    )
    out = [c async for c in AnthropicAdapter().stream("x", model="claude-sonnet-5")]
    assert "".join(out) == "Hi"


@pytest.mark.anyio
@respx.mock
async def test_adapter_skips_non_dict_json_sse_line(monkeypatch):
    # A line that is valid JSON but not a dict (e.g. a bare scalar) must be skipped, not
    # crash the stream with AttributeError from obj.get(...) on a non-dict.
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    sse = (
        "data: 42\n"
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"ok"}}\n'
        'data: {"type":"message_stop"}\n'
    )
    respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(
        return_value=httpx.Response(200, text=sse)
    )
    out = [c async for c in AnthropicAdapter().stream("x", model="claude-sonnet-5")]
    assert "".join(out) == "ok"


@pytest.mark.anyio
@respx.mock
async def test_adapter_raises_on_refusal_stop_reason(monkeypatch):
    # A safety decline is HTTP 200 with stop_reason "refusal" in message_delta -> raise.
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    sse = (
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"pre"}}\n'
        'data: {"type":"message_delta","delta":{"stop_reason":"refusal"}}\n'
        'data: {"type":"message_stop"}\n'
    )
    respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(
        return_value=httpx.Response(200, text=sse)
    )
    with pytest.raises(AnthropicRefusalError):
        [c async for c in AnthropicAdapter().stream("x", model="claude-opus-4-8")]


@pytest.mark.anyio
@respx.mock
async def test_adapter_raises_on_http_error(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(
        return_value=httpx.Response(401, text="unauthorized")
    )
    with pytest.raises(httpx.HTTPStatusError):
        [c async for c in AnthropicAdapter().stream("x", model="claude-opus-4-8")]


def test_select_adapter_routes_claude_to_anthropic_with_key(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.anthropic_api_key", "sk-ant-test")
    choice = select_adapter("local", "claude-opus-4-8")
    assert choice is not None
    assert choice.provider == "anthropic"
    assert choice.tier == 4
    assert isinstance(choice.adapter, AnthropicAdapter)


def test_select_adapter_claude_without_key_is_none(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.anthropic_api_key", None)
    assert select_adapter("local", "claude-sonnet-5") is None


def test_select_adapter_cloud_suffix_still_routes_to_ollama(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.ollama_cloud_api_key", "sk-ollama")
    choice = select_adapter("local", "gpt-oss:120b-cloud")
    assert choice is not None and choice.provider == "ollama_cloud" and choice.tier == 3


@pytest.mark.anyio
@respx.mock
async def test_stream_uses_the_scoped_key(monkeypatch):
    # userA has a BYOK anthropic key; userB does not. The adapter must send userA's key
    # when streaming under scope 'userA', proving scope reaches resolve_key.
    from app.credentials import store
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    store.set("userA", "anthropic", "sk-userA")
    route = respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(
        return_value=httpx.Response(200, text='data: {"type":"message_stop"}\n\n')
    )
    try:
        _ = [c async for c in AnthropicAdapter().stream("x", model="claude-opus-4-8", scope="userA")]
        assert route.calls.last.request.headers["x-api-key"] == "sk-userA"
    finally:
        store.clear("userA", "anthropic")
