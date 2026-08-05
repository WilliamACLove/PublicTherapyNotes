# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json
import uuid

import pytest
import respx
from conftest import _env

from app.config import settings
from app.generation.mindmap_connections import (
    ConnectionNode,
    canonical_pair,
    suggest_connections,
)

N1 = uuid.uuid4()
N2 = uuid.uuid4()
N3 = uuid.uuid4()
NODES = [
    ConnectionNode(id=N1, category="Beliefs", label="Must be perfect", quote="i must be perfect"),
    ConnectionNode(id=N2, category="Strategies", label="Avoids risk", quote="i don't try new things"),
    ConnectionNode(id=N3, category="Needs", label="Wants approval", quote="i need them to like me"),
]


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_canonical_pair_is_order_insensitive():
    assert canonical_pair(N1, N2) == canonical_pair(N2, N1)


@pytest.mark.anyio
async def test_fewer_than_two_nodes_makes_no_call():
    with respx.mock:
        route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(""))
        out = await suggest_connections(NODES[:1])
    assert out == []
    assert not route.called


@pytest.mark.anyio
async def test_valid_pairs_kept_invalid_self_and_malformed_dropped():
    raw = "\n".join([
        json.dumps({"from": 1, "to": 2, "reasoning": "perfectionism drives avoidance"}),  # valid
        json.dumps({"from": 2, "to": 2, "reasoning": "self loop"}),                        # self -> drop
        json.dumps({"from": 1, "to": 9, "reasoning": "handle 9 does not exist"}),          # bad handle -> drop
        "{ not valid json",                                                                # malformed -> drop
        json.dumps({"from": 3, "reasoning": "missing 'to'"}),                              # missing key -> drop
    ]) + "\n"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(raw))
        out = await suggest_connections(NODES)
    assert len(out) == 1
    assert canonical_pair(out[0].from_node_id, out[0].to_node_id) == canonical_pair(N1, N2)
    assert out[0].reasoning == "perfectionism drives avoidance"


@pytest.mark.anyio
async def test_non_integer_handles_dropped():
    raw = "\n".join([
        json.dumps({"from": "1", "to": 2, "reasoning": "string handle"}),   # str -> drop
        json.dumps({"from": True, "to": 2, "reasoning": "bool handle"}),     # bool -> drop (True==1 trap)
        json.dumps({"from": 1, "to": 2, "reasoning": "valid"}),             # kept
    ]) + "\n"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(raw))
        out = await suggest_connections(NODES)
    assert len(out) == 1
    assert out[0].reasoning == "valid"


@pytest.mark.anyio
async def test_reversed_duplicate_within_batch_is_collapsed():
    raw = "\n".join([
        json.dumps({"from": 1, "to": 2, "reasoning": "a"}),
        json.dumps({"from": 2, "to": 1, "reasoning": "same pair reversed"}),  # dup -> drop
    ]) + "\n"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(raw))
        out = await suggest_connections(NODES)
    assert len(out) == 1
