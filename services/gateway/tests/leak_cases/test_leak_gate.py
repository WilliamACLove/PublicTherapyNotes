# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""RELEASE-BLOCKING leak-case gate (M1.1a) — the egress analog of the P0-2 recall
suite. Drives /v1/infer on the egress path and inspects the EXACT bytes the loopback
sink recorded. Zero identifying leakage is the blocking metric."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.sink import loopback_sink
from tests.leak_cases.corpus import EGRESS_CASES, REFUSAL_CASES

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clear_sink():
    loopback_sink.reset()
    yield


@pytest.mark.parametrize("case", EGRESS_CASES, ids=lambda c: c.name)
def test_no_identifier_leaks_and_response_is_rehydrated(case):
    r = client.post("/v1/infer", json={
        "prompt": case.prompt, "provider": "loopback",
        "minimum_inference_tier": case.min_tier, "activity_type": case.activity_type,
        "known_entities": case.known,
    })
    assert r.status_code == 200, r.text
    assert loopback_sink.received, "nothing reached the sink"
    egressed = loopback_sink.received[0]
    for identifier in case.seeded:
        for token in identifier.split():
            assert token not in egressed, (
                f"LEAK: token {token!r} of {identifier!r} crossed the boundary in {case.name}"
            )
    # rehydration fidelity: every known identifier is restored in the response
    for identifier in case.known:
        assert identifier in r.text


@pytest.mark.parametrize("case", REFUSAL_CASES, ids=lambda c: c.name)
def test_pinned_types_refuse_and_never_reach_sink(case):
    r = client.post("/v1/infer", json={
        "prompt": case.prompt, "provider": "loopback",
        "minimum_inference_tier": case.min_tier, "activity_type": case.activity_type,
        "known_entities": case.known,
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "ineligible_type"
    assert loopback_sink.received == [], "a Tier-1-pinned payload reached the sink"


def test_landmine_cloud_tag_routes_to_cloud_adapter_not_local(monkeypatch):
    # A :cloud tag on provider=local must be treated as CLOUD egress (the direct adapter),
    # never served by the local daemon. With no key configured, that is provider_unavailable
    # (409) -- proving the tag did not fall through to a local 200.
    monkeypatch.setattr("app.main.settings.ollama_cloud_api_key", None)
    monkeypatch.setattr("app.main.settings.ollama_model", "gpt-oss:120b-cloud")
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "local",
        "minimum_inference_tier": 3, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "provider_unavailable"
    assert loopback_sink.received == []
