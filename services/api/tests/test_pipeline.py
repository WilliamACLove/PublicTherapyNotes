# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json

import pytest
import respx
from conftest import _env

from app.config import settings
from app.generation import pipeline
from app.generation.targets import build_target


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_collect_runs_two_pass_and_strips_think():
    # Pass-1 modalities, Pass-1 engagement, then Pass-2 synthesis (order of calls).
    responses = iter([
        _env("CBT, cognitive restructuring"),          # modalities
        _env("engaged, receptive"),                    # engagement
        _env("<think>plan</think>**Problem**\nClient reports anxiety.\n"
             "**Intervention**\nCBT used.\n**Response**\nReceptive.\n"
             "**Plan**\nContinue."),                   # synthesis
    ])
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=lambda req: next(responses))
        note, prov = await pipeline.collect("Client reports anxiety.", "Diagnosis: F41.1", "PIRP")
    assert "<think>" not in note and "plan" not in note.split("**Problem**")[0]
    assert "**Problem**" in note and "**Plan**" in note
    assert isinstance(prov, list) and prov


@pytest.mark.anyio
async def test_synthesis_is_the_streamed_pass_only():
    calls = []

    def handler(req):
        calls.append(req.content.decode())
        return _env("**Problem**\nx\n**Intervention**\nx\n**Response**\nx\n**Plan**\nx")

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=handler)
        chunks = [c async for c in pipeline.run_two_pass("in", "ctx", "PIRP")]
    assert "".join(chunks).count("**Problem**") == 1
    assert len(calls) == 3  # 2 analysis + 1 synthesis


async def _aiter(items):
    for item in items:
        yield item


@pytest.mark.anyio
async def test_pass1_analysis_think_is_stripped_before_synthesis_prompt():
    # Whole-branch-review fix: `_gateway_text` (used for the two silent Pass-1
    # analysis calls) used to return raw `r.text`, so a `<think>` block emitted
    # during analysis would flow straight into the Pass-2 synthesis prompt.
    # If the modalities analysis leaks `<think>scratch</think>CBT`, the
    # synthesis request body must contain the cleaned "CBT" but never the
    # scratch reasoning.
    calls = []

    def handler(req):
        calls.append(req.content.decode())
        if len(calls) == 1:
            return _env("<think>scratch</think>CBT")  # modalities
        if len(calls) == 2:
            return _env("engaged, receptive")         # engagement
        return _env("**Problem**\nx\n**Intervention**\nx\n"
                     "**Response**\nx\n**Plan**\nx")   # synthesis

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=handler)
        chunks = [c async for c in pipeline.run_two_pass("in", "ctx", "PIRP")]
    assert "".join(chunks)
    assert len(calls) == 3
    synthesis_request_body = calls[2]
    assert "scratch" not in synthesis_request_body
    assert "CBT" in synthesis_request_body


@pytest.mark.anyio
async def test_filter_think_stream_strips_split_tags():
    chunks = ["A<thi", "nk>secret</thi", "nk>B"]
    out = "".join([c async for c in pipeline.filter_think_stream(_aiter(chunks))])
    assert out == "AB"


@pytest.mark.anyio
async def test_filter_think_stream_passes_through_when_no_think_tags():
    chunks = ["Hello, ", "world", "!"]
    out = "".join([c async for c in pipeline.filter_think_stream(_aiter(chunks))])
    assert out == "Hello, world!"


@pytest.mark.anyio
@respx.mock
async def test_gateway_text_forwards_target_fields():
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("ok")
    )
    target = build_target("gpt-oss:120b-cloud", "session_note",
                          {"name": "Jordan Vance", "identifier": "M1", "date_of_birth": None})
    await pipeline._gateway_text("hello", target)
    body = json.loads(route.calls.last.request.content.decode())
    assert body["model"] == "gpt-oss:120b-cloud"
    assert body["minimum_inference_tier"] == 3
    assert body["provider"] == "local"
    assert body["activity_type"] == "session_note"
    assert "Jordan Vance" in body["known_entities"]


@pytest.mark.anyio
@respx.mock
async def test_gateway_text_default_target_is_byte_identical():
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("ok")
    )
    await pipeline._gateway_text("hello")
    body = json.loads(route.calls.last.request.content.decode())
    assert body == {"prompt": "hello", "minimum_inference_tier": 1, "provider": "local"}
