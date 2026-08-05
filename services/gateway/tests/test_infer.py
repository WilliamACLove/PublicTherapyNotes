# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.main import app

client = TestClient(app)


def _chunk_text(ndjson_body: str) -> str:
    """Extract and concatenate the `chunk` text from an /v1/infer NDJSON envelope body."""
    parts = []
    for line in ndjson_body.splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("type") == "chunk":
            parts.append(obj["text"])
    return "".join(parts)

_CAPTURED: dict = {}

@pytest.fixture(autouse=True)
def fake_ollama(monkeypatch):
    _CAPTURED.clear()
    async def _gen(prompt: str, model: str | None = None):
        _CAPTURED["prompt"] = prompt
        _CAPTURED["model"] = model
        for tok in ["Hel", "lo", "!"]:
            yield tok
    monkeypatch.setattr(main, "stream_generate", _gen)

def test_local_infer_streams_and_flags_no_egress():
    with client.stream("POST", "/v1/infer", json={"prompt": "hi", "minimum_inference_tier": 1}) as r:
        assert r.status_code == 200
        assert r.headers["x-tn-egress"] == "false"
        assert r.headers["x-tn-tier"] == "1"
        assert r.headers["x-tn-provider"] == "local"
        body = "".join(chunk for chunk in r.iter_text())
    assert _chunk_text(body) == "Hello!"

def test_cloud_provider_without_tier_floor_is_refused_409():
    # Task 5 supersedes the old blanket 501: a non-local provider now runs through
    # the real firewall. With the default minimum_inference_tier=1 (local-only),
    # egress is ineligible on the tier floor -- refused, never silently escalated.
    r = client.post("/v1/infer", json={"prompt": "hi", "provider": "openai"})
    assert r.status_code == 409
    assert r.headers["X-TN-Refusal-Reason"] == "tier_floor"

def test_invalid_floor_422():
    r = client.post("/v1/infer", json={"prompt": "hi", "minimum_inference_tier": 9})
    assert r.status_code == 422

def test_tiers_endpoint_lists_cloud_as_unavailable(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.ollama_cloud_api_key", None)
    data = client.get("/v1/tiers").json()
    by_tier = {t["tier"]: t for t in data}
    assert by_tier[1]["available"] is True
    assert by_tier[2]["available"] is False
    assert by_tier[3]["available"] is False


def test_infer_forwards_per_request_local_model():
    with client.stream("POST", "/v1/infer", json={"prompt": "hi", "model": "gemma4:e4b-mlx"}) as r:
        assert r.status_code == 200
        _ = "".join(r.iter_text())
    assert _CAPTURED["model"] == "gemma4:e4b-mlx"


def test_infer_omitted_model_defaults_to_config():
    with client.stream("POST", "/v1/infer", json={"prompt": "hi"}) as r:
        assert r.status_code == 200
        _ = "".join(r.iter_text())
    assert _CAPTURED["model"] == settings.ollama_model


def test_infer_cloud_tagged_model_with_local_provider_routes_to_cloud(monkeypatch):
    # A cloud-tagged model, even with provider defaulting to "local", routes to the
    # direct-API cloud adapter (key-gated) — never the faked local daemon (the landmine).
    monkeypatch.setattr(settings, "ollama_cloud_api_key", "sk-test")
    with respx.mock:
        cloud = respx.post(f"{settings.ollama_cloud_base_url}/api/generate").mock(
            return_value=httpx.Response(200, text='{"response":"ok","done":true}\n')
        )
        with client.stream("POST", "/v1/infer", json={
            "prompt": "hi", "model": "gpt-oss:120b-cloud",
            "minimum_inference_tier": 3, "activity_type": "session_note",
        }) as r:
            assert r.status_code == 200
            assert r.headers["x-tn-egress"] == "true"
            assert r.headers["x-tn-provider"] == "ollama_cloud"
            assert r.headers["x-tn-tier"] == "3"
            _ = "".join(r.iter_text())
    assert "model" not in _CAPTURED           # local stream_generate was never called
    import json
    body = json.loads(cloud.calls.last.request.content.decode())
    assert body["model"] == "gpt-oss:120b-cloud"
