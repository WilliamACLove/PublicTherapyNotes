# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _lines(resp):
    return [json.loads(ln) for ln in resp.text.splitlines() if ln.strip()]


def test_local_infer_is_ndjson_with_null_meta(monkeypatch):
    async def fake_stream(prompt, model=None):
        yield "hello "
        yield "world"
    monkeypatch.setattr("app.main.stream_generate", fake_stream)
    r = client.post("/v1/infer", json={"prompt": "hi", "provider": "local"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-ndjson")
    lines = _lines(r)
    assert lines[0] == {"type": "meta", "masked_prompt": None}
    assert "".join(ln["text"] for ln in lines if ln["type"] == "chunk") == "hello world"
    assert lines[-1] == {"type": "meta", "raw_response": None, "substitutions": []}


def test_cloud_infer_carries_masked_prompt_and_raw_response(monkeypatch):
    # Force the egress path with a fake adapter that echoes the placeholder text back.
    from app.providers.registry import AdapterChoice

    class _FakeAdapter:
        async def stream(self, masked_text, tag, scope):
            # "Jane" is passed as a known_entity below, so the real scrubber assigns it the
            # [CLIENT_KNOWN_1] placeholder (known-entity recognition takes precedence over
            # presidio's generic PERSON NER) -- echo that placeholder back.
            yield "note about [CLIENT_KNOWN_1]"

    monkeypatch.setattr("app.main.resolves_to_egress", lambda provider, tag: True)
    monkeypatch.setattr("app.main.select_adapter",
                        lambda p, t, s: AdapterChoice(adapter=_FakeAdapter(), provider="anthropic", tier=4))
    r = client.post("/v1/infer", json={
        "prompt": "Jane discussed her session.", "provider": "anthropic",
        "model": "claude-opus-4-8", "minimum_inference_tier": 4,
        "known_entities": ["Jane"],
    })
    assert r.status_code == 200
    lines = _lines(r)
    meta_lead = lines[0]
    assert meta_lead["type"] == "meta"
    assert "Jane" not in meta_lead["masked_prompt"]        # scrubbed before egress
    meta_trail = lines[-1]
    assert "Jane" not in meta_trail["raw_response"]         # model only ever saw placeholders
    # the rehydrated response the api receives DOES contain the real name:
    assert "Jane" in "".join(ln["text"] for ln in lines if ln["type"] == "chunk")
    assert any(s["replacement"] == "Jane" for s in meta_trail["substitutions"])
