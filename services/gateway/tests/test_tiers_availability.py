# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from fastapi.testclient import TestClient

from app.config import settings
from app.credentials import store as _cred_store
from app.main import app
from app.tiers import available_tiers

client = TestClient(app)


def _tier(payload, n):
    return next(t for t in payload if t["tier"] == n)


def test_tier3_unavailable_without_key(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.ollama_cloud_api_key", None)
    assert 3 not in available_tiers()
    body = client.get("/v1/tiers").json()
    t3 = _tier(body, 3)
    assert t3["available"] is False
    assert "OLLAMA_CLOUD_API_KEY" in t3["reason"]


def test_tier3_available_with_key(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.ollama_cloud_api_key", "sk-test")
    assert available_tiers()[3] == "ollama_cloud"
    body = client.get("/v1/tiers").json()
    assert _tier(body, 3)["available"] is True


def test_tier1_always_available(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.ollama_cloud_api_key", None)
    assert available_tiers()[1] == "local"


def test_tier4_unavailable_without_key(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.anthropic_api_key", None)
    assert 4 not in available_tiers()
    body = client.get("/v1/tiers").json()
    t4 = _tier(body, 4)
    assert t4["available"] is False
    assert "ANTHROPIC_API_KEY" in t4["reason"]


def test_tier4_available_with_key(monkeypatch):
    monkeypatch.setattr("app.credentials.settings.anthropic_api_key", "sk-ant-test")
    assert available_tiers()[4] == "anthropic"
    body = client.get("/v1/tiers").json()
    assert _tier(body, 4)["available"] is True


def test_tier4_available_from_store_key_when_no_env(monkeypatch):
    # No .env key, but a BYOK store key -> Tier 4 available (proves resolve_key drives it).
    monkeypatch.setattr("app.credentials.settings.anthropic_api_key", None)
    _cred_store.set("", "anthropic", "sk-byok")
    try:
        assert available_tiers()[4] == "anthropic"
    finally:
        _cred_store.clear("", "anthropic")


def test_available_tiers_are_per_scope(monkeypatch):
    from app.credentials import store
    from app.tiers import available_tiers
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "ollama_cloud_api_key", None)
    store.set("userA", "anthropic", "sk-a")
    try:
        assert available_tiers("userA") == {1: "local", 4: "anthropic"}   # A unlocked tier 4
        assert available_tiers("userB") == {1: "local"}                   # B did not
    finally:
        store.clear("userA", "anthropic")
