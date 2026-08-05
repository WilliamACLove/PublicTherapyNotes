# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
import json
from typing import ClassVar

import pytest

from app.generation import pipeline


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_gateway_text_appends_audit_record():
    # Exercise the real _record wrapper around a stubbed transport:
    audit: list = []
    rec = pipeline._record_call(label="synthesis", prompt="raw prompt", meta={
        "masked_prompt": "sent [PERSON_1]", "raw_response": "raw [PERSON_1]",
        "substitutions": [{"placeholder": "[PERSON_1]", "replacement": "Jane"}],
        "X-TN-Provider": "anthropic", "X-TN-Tier": "4", "X-TN-Egress": "true",
        "X-TN-Entities-Redacted": "1"}, response="the response")
    audit.append(rec)
    assert audit[0]["label"] == "synthesis"
    assert audit[0]["egress"] is True
    assert audit[0]["provider"] == "anthropic"
    assert audit[0]["tier"] == 4
    assert audit[0]["sent"] == "sent [PERSON_1]"        # cloud -> masked
    assert audit[0]["response"] == "the response"
    assert audit[0]["raw_response"] == "raw [PERSON_1]"
    assert audit[0]["substitutions"][0]["replacement"] == "Jane"
    assert audit[0]["entities_redacted"] == 1


def test_record_call_local_uses_raw_prompt_as_sent():
    rec = pipeline._record_call(label="synthesis", prompt="raw local prompt",
                               meta={"masked_prompt": None, "X-TN-Egress": "false",
                                     "X-TN-Provider": "local", "X-TN-Tier": "1"},
                               response="local note")
    assert rec["egress"] is False
    assert rec["sent"] == "raw local prompt"            # local -> raw (no masking)
    assert rec["raw_response"] is None
    assert rec["substitutions"] == []


def _ndjson(*objs):
    return "".join(json.dumps(o) + "\n" for o in objs)


@pytest.mark.anyio
async def test_gateway_text_audit_capture_end_to_end(monkeypatch):
    # Drives the real choke point (`audit.append(_record_call(...))` inside `_gateway_text`)
    # through a fake cloud envelope, not just `_record_call` in isolation.
    body = _ndjson(
        {"type": "meta", "masked_prompt": "sent [PERSON_1]"},
        {"type": "chunk", "text": "note about Jane"},
        {"type": "meta", "raw_response": "note about [PERSON_1]",
         "substitutions": [{"placeholder": "[PERSON_1]", "replacement": "Jane"}]},
    )

    class _Resp:
        text = body
        headers: ClassVar[dict[str, str]] = {"X-TN-Egress": "true", "X-TN-Provider": "anthropic", "X-TN-Tier": "4",
                   "X-TN-Entities-Redacted": "1"}
        def raise_for_status(self): pass

    class _Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): return _Resp()

    monkeypatch.setattr(pipeline.httpx, "AsyncClient", _Client)
    acc: list = []
    text = await pipeline._gateway_text("raw prompt", meta_out={}, audit=acc, label="synthesis")

    assert text == "note about Jane"
    assert len(acc) == 1
    assert acc[0]["label"] == "synthesis"
    assert acc[0]["sent"] == "sent [PERSON_1]"          # cloud -> masked, NOT the raw prompt
    assert acc[0]["response"] == "note about Jane"
    assert acc[0]["raw_response"] == "note about [PERSON_1]"
    assert acc[0]["egress"] is True
    assert acc[0]["substitutions"][0]["replacement"] == "Jane"


@pytest.mark.anyio
async def test_gateway_stream_audit_capture_cloud_path(monkeypatch):
    # Mutation-proof for the Critical: _gateway_stream must thread the X-TN-* headers into
    # meta_out (not just headers_out), or the synthesis audit record for a CLOUD call comes
    # out mislabeled local (egress=False) with the RAW real-name prompt as "sent".
    body = _ndjson(
        {"type": "meta", "masked_prompt": "note about [PERSON_1]"},
        {"type": "chunk", "text": "note about Jane"},
        {"type": "meta", "raw_response": "note about [PERSON_1]",
         "substitutions": [{"placeholder": "[PERSON_1]", "replacement": "Jane"}]},
    )

    class _StreamResp:
        headers: ClassVar[dict[str, str]] = {"X-TN-Egress": "true", "X-TN-Provider": "anthropic", "X-TN-Tier": "4",
                   "X-TN-Entities-Redacted": "1"}
        def raise_for_status(self): pass
        async def aiter_text(self):
            yield body

    class _StreamCtx:
        async def __aenter__(self): return _StreamResp()
        async def __aexit__(self, *a): return False

    class _Client:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k): return _StreamCtx()

    monkeypatch.setattr(pipeline.httpx, "AsyncClient", _Client)
    acc: list = []
    collected = []
    async for piece in pipeline._gateway_stream(
        "raw prompt mentioning Jane", audit=acc, label="synthesis"
    ):
        collected.append(piece)

    assert "".join(collected) == "note about Jane"
    assert len(acc) == 1
    assert acc[0]["egress"] is True
    assert acc[0]["provider"] == "anthropic"
    assert acc[0]["tier"] == 4
    assert acc[0]["sent"] == "note about [PERSON_1]"        # masked payload, NOT the raw prompt
    assert "Jane" not in acc[0]["sent"]
    assert acc[0]["response"] == "note about Jane"
    assert acc[0]["raw_response"] == "note about [PERSON_1]"
    assert acc[0]["entities_redacted"] == 1
