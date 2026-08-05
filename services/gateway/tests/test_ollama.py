# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import httpx
import pytest
import respx

from app.config import settings
from app.ollama import stream_generate


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_stream_generate_happy_path_yields_tokens_until_done():
    ndjson = (
        '{"response":"Hel"}\n'
        '{"response":"lo"}\n'
        '{"response":"","done":true}\n'
    )
    with respx.mock:
        respx.post(f"{settings.ollama_base_url}/api/generate").mock(
            return_value=httpx.Response(200, text=ndjson)
        )
        chunks = [chunk async for chunk in stream_generate("hi")]

    assert "".join(chunks) == "Hello"


@pytest.mark.anyio
async def test_stream_generate_http_status_error_yields_marker_not_raise():
    with respx.mock:
        respx.post(f"{settings.ollama_base_url}/api/generate").mock(
            return_value=httpx.Response(500)
        )
        chunks = [chunk async for chunk in stream_generate("hi")]

    assert len(chunks) == 1
    assert "error" in chunks[0].lower()
    assert "unavailable" in chunks[0].lower()


@pytest.mark.anyio
async def test_stream_generate_connect_error_yields_marker_not_raise():
    with respx.mock:
        respx.post(f"{settings.ollama_base_url}/api/generate").mock(
            side_effect=httpx.ConnectError("connection refused")
        )
        chunks = [chunk async for chunk in stream_generate("hi")]

    assert len(chunks) == 1
    assert "error" in chunks[0].lower()
    assert "unavailable" in chunks[0].lower()


@pytest.mark.anyio
async def test_stream_generate_uses_per_request_model():
    ndjson = '{"response":"ok","done":true}\n'
    with respx.mock:
        route = respx.post(f"{settings.ollama_base_url}/api/generate").mock(
            return_value=httpx.Response(200, text=ndjson)
        )
        _ = [c async for c in stream_generate("hi", model="gemma4:e4b-mlx")]
    import json
    body = json.loads(route.calls.last.request.content.decode())
    assert body["model"] == "gemma4:e4b-mlx"


@pytest.mark.anyio
async def test_stream_generate_defaults_to_config_model_when_none():
    ndjson = '{"response":"ok","done":true}\n'
    with respx.mock:
        route = respx.post(f"{settings.ollama_base_url}/api/generate").mock(
            return_value=httpx.Response(200, text=ndjson)
        )
        _ = [c async for c in stream_generate("hi")]
    import json
    body = json.loads(route.calls.last.request.content.decode())
    assert body["model"] == settings.ollama_model
