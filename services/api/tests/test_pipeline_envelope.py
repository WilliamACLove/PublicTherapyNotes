# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
import json
from typing import ClassVar

import pytest

from app.generation import pipeline


def _ndjson(*objs):
    return "".join(json.dumps(o) + "\n" for o in objs)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_gateway_text_parses_ndjson_and_captures_meta(monkeypatch):
    body = _ndjson(
        {"type": "meta", "masked_prompt": "sent [PERSON_1]"},
        {"type": "chunk", "text": "hello "},
        {"type": "chunk", "text": "Jane"},
        {"type": "meta", "raw_response": "hello [PERSON_1]",
         "substitutions": [{"placeholder": "[PERSON_1]", "replacement": "Jane"}]},
    )

    class _Resp:
        text = body
        headers: ClassVar[dict[str, str]] = {"X-TN-Provider": "anthropic", "X-TN-Tier": "4", "X-TN-Egress": "true",
                   "X-TN-Entities-Redacted": "1"}
        def raise_for_status(self): pass

    class _Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): return _Resp()

    monkeypatch.setattr(pipeline.httpx, "AsyncClient", _Client)
    meta: dict = {}
    text = await pipeline._gateway_text("prompt", meta_out=meta)
    assert text == "hello Jane"
    assert meta["masked_prompt"] == "sent [PERSON_1]"
    assert meta["raw_response"] == "hello [PERSON_1]"
    assert meta["substitutions"] == [{"placeholder": "[PERSON_1]", "replacement": "Jane"}]
    assert meta["X-TN-Provider"] == "anthropic"


@pytest.mark.anyio
async def test_gateway_stream_reassembles_lines_split_across_network_chunks(monkeypatch):
    # The full NDJSON body, split mid-line across simulated network fragments so the
    # `_gateway_stream` line buffer must rejoin them before parsing each JSON object.
    fragments = [
        '{"type":"meta","mask',
        'ed_prompt":null}\n{"type":"chunk","te',
        'xt":"hello "}\n{"type":"chun',
        'k","text":"world"}\n',
    ]
    # Sanity: fragments really do reconstruct the intended NDJSON body when joined.
    assert "".join(fragments) == (
        '{"type":"meta","masked_prompt":null}\n'
        '{"type":"chunk","text":"hello "}\n'
        '{"type":"chunk","text":"world"}\n'
    )

    class _StreamResp:
        headers: ClassVar[dict[str, str]] = {}
        def raise_for_status(self): pass
        async def aiter_text(self):
            for frag in fragments:
                yield frag

    class _StreamCtx:
        async def __aenter__(self): return _StreamResp()
        async def __aexit__(self, *a): return False

    class _Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k): return _StreamCtx()

    monkeypatch.setattr(pipeline.httpx, "AsyncClient", _Client)
    collected = []
    async for piece in pipeline._gateway_stream("prompt"):
        collected.append(piece)
    assert "".join(collected) == "hello world"
