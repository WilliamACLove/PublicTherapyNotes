# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pytest

from app.anonymization.scrubber import rehydrate_async
from app.sink import loopback_sink


@pytest.fixture
def anyio_backend():
    # Matches the gateway's established async-test convention (see tests/test_ollama.py).
    return "asyncio"


async def _aiter(items):
    for it in items:
        yield it


@pytest.mark.anyio
async def test_rehydrate_async_restores_split_placeholder():
    reverse_map = {"[PERSON_1]": "Jane"}
    out = [p async for p in rehydrate_async(_aiter(["Hi [PER", "SON_1] there"]), reverse_map)]
    assert "".join(out) == "Hi Jane there"


@pytest.mark.anyio
async def test_loopback_sink_stream_is_async_and_records():
    loopback_sink.reset()
    out = [c async for c in loopback_sink.stream("[PERSON_1] hi", model="test-model")]
    assert loopback_sink.received == ["[PERSON_1] hi"]
    assert "".join(out).strip() == "[PERSON_1] hi"
