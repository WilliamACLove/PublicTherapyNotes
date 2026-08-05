# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.sink import loopback_sink

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clear_sink():
    loopback_sink.reset()
    yield


def test_local_path_unchanged_no_scrub():
    # provider=local + non-cloud tag -> local path, honest headers, nothing egressed.
    r = client.post("/v1/infer", json={"prompt": "hello", "provider": "local"})
    assert r.headers["X-TN-Egress"] == "false"
    assert r.headers["X-TN-Anonymization"] == "not_applicable_local"
    assert loopback_sink.received == []


def test_egress_via_loopback_scrubs_before_sink_and_sets_receipt():
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "loopback",
        "minimum_inference_tier": 3, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 200
    assert r.headers["X-TN-Egress"] == "true"
    assert r.headers["X-TN-Anonymization"] == "applied"
    assert loopback_sink.received and "Jordan Vance" not in loopback_sink.received[0]
    assert "Jordan Vance" in r.text


def test_recorded_session_refuses_before_any_adapter():
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "loopback",
        "minimum_inference_tier": 3, "activity_type": "recorded_session",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "ineligible_type"
    assert loopback_sink.received == []


def test_cloud_provider_without_key_is_provider_unavailable(monkeypatch):
    monkeypatch.setattr(settings, "ollama_cloud_api_key", None)
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "ollama_cloud",
        "minimum_inference_tier": 3, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "provider_unavailable"
    assert loopback_sink.received == []


def test_tier_floor_local_only_refuses_egress():
    # min_tier=1 permits only local -> egress refused with tier_floor, proven through a real
    # HTTP POST (not just the egress_decision unit test).
    r = client.post("/v1/infer", json={
        "prompt": "x", "provider": "loopback",
        "minimum_inference_tier": 1, "activity_type": "session_note",
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "tier_floor"
    assert loopback_sink.received == []


def test_landmine_cloud_tag_routes_to_cloud_adapter_not_local(monkeypatch):
    # provider=local but the resolved tag is a :cloud tag -> egress, and it must resolve to
    # the CLOUD adapter, never the local daemon. With no key, that means provider_unavailable
    # (proving it is NOT served locally). A local model would have returned 200 X-TN-Egress:false.
    monkeypatch.setattr(settings, "ollama_cloud_api_key", None)
    monkeypatch.setattr(settings, "ollama_model", "gpt-oss:120b-cloud")
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "local",
        "minimum_inference_tier": 3, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "provider_unavailable"
    assert loopback_sink.received == []


def test_claude_tag_without_key_is_provider_unavailable_not_local(monkeypatch):
    # provider=local but a claude-* model -> egress, and it must resolve to the ANTHROPIC
    # adapter, never the local daemon. With no key -> provider_unavailable (proves NOT local:
    # a local model would have returned 200 X-TN-Egress:false).
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "local", "model": "claude-opus-4-8",
        "minimum_inference_tier": 4, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "provider_unavailable"
    assert loopback_sink.received == []


@respx.mock
def test_claude_tag_with_key_egresses_scrubbed_and_rehydrates(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test")
    # The masked entity comes back inside the (mocked) Anthropic completion; rehydration
    # restores the real name. The EGRESSED body must never contain "Jordan Vance".
    captured = {}

    def _echo(request: httpx.Request) -> httpx.Response:
        # Echo the ACTUAL masked prompt back as the completion, so rehydration is observable
        # without hardcoding a placeholder string the scrubber may not emit (mirrors the
        # loopback-egress test's echo-and-rehydrate pattern).
        captured["body"] = request.content.decode()
        masked = json.loads(captured["body"])["messages"][0]["content"]
        delta = json.dumps({"type": "content_block_delta", "index": 0,
                            "delta": {"type": "text_delta", "text": masked}})
        sse = f"data: {delta}\n" 'data: {"type":"message_stop"}\n'
        return httpx.Response(200, text=sse)

    respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(side_effect=_echo)
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "local", "model": "claude-opus-4-8",
        "minimum_inference_tier": 4, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 200, r.text
    assert r.headers["X-TN-Egress"] == "true"
    assert r.headers["X-TN-Provider"] == "anthropic"
    assert r.headers["X-TN-Tier"] == "4"
    assert r.headers["X-TN-Anonymization"] == "applied"
    # Scrubbed BEFORE egress: the real name never reached Anthropic.
    assert "Jordan Vance" not in captured["body"]
    assert "claude-opus-4-8" in captured["body"]
    # Rehydrated on the way back to the caller.
    assert "Jordan Vance" in r.text


@respx.mock
def test_infer_egress_is_gated_by_the_request_scope(monkeypatch):
    from app.credentials import store

    monkeypatch.setattr(settings, "anthropic_api_key", None)
    store.set("userA", "anthropic", "sk-a")
    body = {
        "prompt": "hello", "provider": "anthropic", "model": "claude-opus-4-8",
        "minimum_inference_tier": 4, "activity_type": "session_note",
    }
    try:
        # userB (no key) -> provider_unavailable (409): no key resolves for this scope.
        rb = client.post("/v1/infer", json=body, headers={"X-TN-User-Scope": "userB"})
        assert rb.status_code == 409
        assert rb.headers["X-TN-Refusal-Reason"] == "provider_unavailable"

        # userA (has key) -> NOT provider_unavailable: A's key resolves, adapter is selected.
        # Mock the live Anthropic call (mirrors test_claude_tag_with_key_egresses...'s echo).
        def _echo(request: httpx.Request) -> httpx.Response:
            masked = json.loads(request.content.decode())["messages"][0]["content"]
            delta = json.dumps({"type": "content_block_delta", "index": 0,
                                "delta": {"type": "text_delta", "text": masked}})
            sse = f"data: {delta}\n" 'data: {"type":"message_stop"}\n'
            return httpx.Response(200, text=sse)

        respx.post(f"{settings.anthropic_base_url}/v1/messages").mock(side_effect=_echo)
        ra = client.post("/v1/infer", json=body, headers={"X-TN-User-Scope": "userA"})
        assert ra.status_code != 409 or ra.headers.get("X-TN-Refusal-Reason") != "provider_unavailable"
    finally:
        store.clear("userA", "anthropic")


# ── the loopback provider is a TEST DOUBLE and must not be routable in production ──────
#
# It reports `egress=true` and tier 3 while doing no network at all, so a request that
# reached it would write a positively FALSE egress claim into the note's provenance --
# on a trust receipt that reads provenance without knowing better. Nothing sends it
# today, but "the api never sends it" is a convention, not a guard. This makes it one.

def test_loopback_is_disabled_by_default():
    """The production default. Asserted on a FRESH Settings() rather than the process-wide
    singleton, which the autouse fixture in conftest deliberately turns on for the suite --
    reading the singleton here would assert the test rig, not the shipped default."""
    from app.config import Settings

    assert Settings().enable_loopback_provider is False


def test_loopback_refuses_when_not_enabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_loopback_provider", False)
    r = client.post("/v1/infer", json={
        "prompt": "Jordan Vance attended.", "provider": "loopback",
        "minimum_inference_tier": 3, "activity_type": "session_note",
        "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "provider_unavailable"
    assert r.headers["X-TN-Egress"] == "false"
    assert loopback_sink.received == [], "a disabled provider still reached the sink"
