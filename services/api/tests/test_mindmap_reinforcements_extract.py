# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json
import uuid

import pytest
import respx
from conftest import _env

from app.config import settings
from app.generation.mindmap_reinforcements import (
    ReinforceTarget,
    extract_reinforcements,
)

T1 = uuid.uuid4()
T2 = uuid.uuid4()
TARGETS = [
    ReinforceTarget(id=T1, category="Beliefs", label="Sees herself as a burden", quote="i am too much for people"),
    ReinforceTarget(id=T2, category="Strategies", label="Avoids new things", quote="i don't try new things"),
]
CAPTURE = "She said again that she feels like a burden to everyone around her."


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_no_targets_makes_no_call():
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(""))
        out = await extract_reinforcements(CAPTURE, [])
    assert out == []
    assert not route.called


@pytest.mark.anyio
async def test_empty_capture_makes_no_call():
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(""))
        out = await extract_reinforcements("   ", TARGETS)
    assert out == []
    assert not route.called


@pytest.mark.anyio
async def test_valid_kept_bad_handle_and_malformed_dropped():
    raw = "\n".join([
        json.dumps({"target": 1, "quote": "feels like a burden", "reasoning": "restates the burden belief"}),  # valid
        json.dumps({"target": 9, "quote": "x", "reasoning": "handle 9 does not exist"}),   # bad handle -> drop
        json.dumps({"target": True, "quote": "x", "reasoning": "bool handle"}),            # bool -> drop (True==1 trap)
        json.dumps({"target": "1", "quote": "x", "reasoning": "string handle"}),           # str -> drop
        "{ not valid json",                                                                # malformed -> drop
        json.dumps({"target": 2, "reasoning": "missing quote"}),                            # missing key -> drop
    ]) + "\n"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(raw))
        out = await extract_reinforcements(CAPTURE, TARGETS)
    assert len(out) == 1
    assert out[0].target_node_id == T1
    assert out[0].quote == "feels like a burden"
    assert out[0].reasoning == "restates the burden belief"


@pytest.mark.anyio
async def test_duplicate_target_quote_within_batch_collapsed():
    raw = "\n".join([
        json.dumps({"target": 1, "quote": "feels like a burden", "reasoning": "a"}),
        json.dumps({"target": 1, "quote": "feels like a burden", "reasoning": "same (target,quote) again"}),
    ]) + "\n"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(raw))
        out = await extract_reinforcements(CAPTURE, TARGETS)
    assert len(out) == 1
