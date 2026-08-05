# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pytest

from app.anonymization.receipt import Receipt
from app.sink import loopback_sink


@pytest.fixture
def anyio_backend():
    # Matches the gateway's established async-test convention (see tests/test_ollama.py).
    return "asyncio"


@pytest.mark.anyio
async def test_loopback_sink_records_exact_payload_and_echoes():
    loopback_sink.reset()
    out = "".join([c async for c in loopback_sink.stream("[PERSON_1] said hi", model="test-model")])
    assert loopback_sink.received == ["[PERSON_1] said hi"]
    assert "[PERSON_1]" in out  # echoes the (masked) payload back


def test_receipt_headers_applied():
    r = Receipt(egress=True, anonymization="applied", entities_redacted=3,
                entities_by_type={"PERSON": 2, "DOB": 1}, verified=True)
    h = r.headers()
    assert h["X-TN-Egress"] == "true"
    assert h["X-TN-Anonymization"] == "applied"
    assert h["X-TN-Entities-Redacted"] == "3"
    assert h["X-TN-Verified"] == "true"
    assert "X-TN-Refusal-Reason" not in h


def test_receipt_headers_refused_carries_reason():
    r = Receipt(egress=False, anonymization="refused", entities_redacted=0,
                entities_by_type={}, verified=False, refusal_reason="ineligible_type")
    h = r.headers()
    assert h["X-TN-Anonymization"] == "refused"
    assert h["X-TN-Refusal-Reason"] == "ineligible_type"
