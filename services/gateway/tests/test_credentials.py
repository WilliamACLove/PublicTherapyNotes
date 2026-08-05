# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.credentials import InMemoryCredentialStore, key_source, resolve_key, store
from app.main import app

client = TestClient(app)

_A = "user-a"
_B = "user-b"


@pytest.fixture(autouse=True)
def _reset_store():
    for scope in (_A, _B, ""):
        for p in ("anthropic", "ollama_cloud", "test_provider"):
            store.clear(scope, p)
    yield
    for scope in (_A, _B, ""):
        for p in ("anthropic", "ollama_cloud", "test_provider"):
            store.clear(scope, p)


def test_in_memory_store_is_scoped():
    s = InMemoryCredentialStore()
    assert s.get(_A, "anthropic") is None
    s.set(_A, "anthropic", "sk-a")
    assert s.get(_A, "anthropic") == "sk-a"
    assert s.get(_B, "anthropic") is None          # a different scope does NOT see it
    s.clear(_A, "anthropic")
    assert s.get(_A, "anthropic") is None


def test_clear_one_scope_leaves_another_untouched():
    s = InMemoryCredentialStore()
    s.set(_A, "anthropic", "sk-a")
    s.set(_B, "anthropic", "sk-b")
    s.clear(_A, "anthropic")
    assert s.get(_A, "anthropic") is None
    assert s.get(_B, "anthropic") == "sk-b"


def test_resolve_key_per_scope_then_env_fallback(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-env")
    assert resolve_key("anthropic", _A) == "sk-env"        # A has no key -> .env
    store.set(_A, "anthropic", "sk-a")
    assert resolve_key("anthropic", _A) == "sk-a"          # A's own key wins
    assert resolve_key("anthropic", _B) == "sk-env"        # B still only sees .env
    assert resolve_key("anthropic", "") == "sk-env"        # empty scope -> .env only
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    assert resolve_key("anthropic", _B) is None            # B: no key, no .env
    assert resolve_key("anthropic", _A) == "sk-a"          # A still has its own


def test_key_source_per_scope(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    assert key_source("anthropic", _A) == "none"
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-env")
    assert key_source("anthropic", _A) == "deployment"     # only the global .env
    store.set(_A, "anthropic", "sk-a")
    assert key_source("anthropic", _A) == "byok"           # A's own key
    assert key_source("anthropic", _B) == "deployment"     # B still just .env
    assert key_source("local", _A) == "none"               # local has no key concept


def test_post_requires_scope_header():
    # No X-TN-User-Scope -> 400 (a key must belong to a user).
    r = client.post("/v1/credentials", json={"provider": "anthropic", "key": "sk-x"})
    assert r.status_code == 400
    assert "sk-x" not in r.text


def test_post_stores_under_scope_and_delete_clears(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    r = client.post("/v1/credentials", json={"provider": "anthropic", "key": "sk-a"},
                    headers={"X-TN-User-Scope": _A})
    assert r.status_code == 200
    assert "sk-a" not in r.text                             # never echoes the key
    assert resolve_key("anthropic", _A) == "sk-a"
    assert resolve_key("anthropic", _B) is None             # scoped, not global
    # Delete also requires + honors the scope.
    assert client.delete("/v1/credentials/anthropic").status_code == 400   # no scope
    r = client.delete("/v1/credentials/anthropic", headers={"X-TN-User-Scope": _A})
    assert r.status_code == 200
    assert resolve_key("anthropic", _A) is None


def test_post_empty_key_is_rejected():
    h = {"X-TN-User-Scope": _A}
    assert client.post("/v1/credentials", json={"provider": "anthropic", "key": ""},
                       headers=h).status_code == 422
    assert client.post("/v1/credentials", json={"provider": "", "key": "sk"},
                       headers=h).status_code == 422
