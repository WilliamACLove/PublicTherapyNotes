# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json

import pytest
import respx
from conftest import _env

from app.config import settings
from app.generation.mindmap import extract_grounded_nodes

CAPTURE = "Client said she feels like she must be perfect or people will leave. She also values honesty."


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_grounded_kept_ungrounded_dropped():
    candidates = "\n".join([
        json.dumps({"category": "Beliefs", "label": "Must be perfect to be accepted",
                    "quote": "she must be perfect or people will leave"}),   # verbatim-ish -> grounds
        json.dumps({"category": "Values", "label": "Values honesty", "quote": "values honesty"}),  # grounds
        json.dumps({"category": "Beliefs", "label": "Fabricated", "quote": "the client is a pilot"}),  # NOT in text -> dropped
        json.dumps({"category": "NotAReal", "label": "bad category", "quote": "values honesty"}),  # bad category -> dropped
        "{ this is malformed json",                                          # malformed -> dropped
    ]) + "\n"
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(candidates))
        nodes = await extract_grounded_nodes(CAPTURE)
    labels = {n.label for n in nodes}
    assert "Values honesty" in labels
    assert "Fabricated" not in labels          # ungrounded quote dropped
    assert "bad category" not in labels        # invalid category dropped
    assert all(n.category in ("Beliefs", "Values") for n in nodes)
    assert all(n.stage in ("exact", "tolerant") for n in nodes)
