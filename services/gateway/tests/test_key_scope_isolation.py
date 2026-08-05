# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""C release gate: a therapist's cloud key is THEIRS. User A setting a key must never
change user B's key_source or which key resolves for B. The analog of sub-project B's
cross-user data-isolation guard."""

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.credentials import key_source, resolve_key, store
from app.main import app

client = TestClient(app)
_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "ollama_cloud_api_key", None)
    for s in (_A, _B):
        store.clear(s, "anthropic")
        store.clear(s, "ollama_cloud")
    yield
    for s in (_A, _B):
        store.clear(s, "anthropic")
        store.clear(s, "ollama_cloud")


def test_userA_key_never_resolves_for_userB():
    # A sets a key via the real endpoint under A's scope.
    assert client.post("/v1/credentials", json={"provider": "anthropic", "key": "sk-A-secret"},
                       headers={"X-TN-User-Scope": _A}).status_code == 200
    # Resolver: A gets A's key; B gets nothing (no key, no .env fallback in this fixture).
    assert resolve_key("anthropic", _A) == "sk-A-secret"
    assert resolve_key("anthropic", _B) is None
    assert resolve_key("anthropic", _B) != "sk-A-secret"      # never A's key


def test_userB_models_show_none_not_userA_byok():
    client.post("/v1/credentials", json={"provider": "anthropic", "key": "sk-A-secret"},
                headers={"X-TN-User-Scope": _A})
    ra = client.get("/v1/models", headers={"X-TN-User-Scope": _A}).json()
    rb = client.get("/v1/models", headers={"X-TN-User-Scope": _B}).json()

    def _src(body, provider):
        return next(p for p in body["providers"] if p["provider"] == provider)["key_source"]

    assert _src(ra, "anthropic") == "byok"        # A sees its own
    assert _src(rb, "anthropic") == "none"        # B sees none, NOT 'byok'


def test_deployment_fallback_is_shared_but_byok_is_not(monkeypatch):
    # With a global .env deployment key, a keyless B sees 'deployment' (shared, disclosed),
    # while A's OWN key still resolves for A only.
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-deployment")
    client.post("/v1/credentials", json={"provider": "anthropic", "key": "sk-A-secret"},
                headers={"X-TN-User-Scope": _A})
    assert resolve_key("anthropic", _A) == "sk-A-secret"      # A's own overrides .env
    assert resolve_key("anthropic", _B) == "sk-deployment"    # B falls back to shared .env
    assert key_source("anthropic", _A) == "byok"
    assert key_source("anthropic", _B) == "deployment"
