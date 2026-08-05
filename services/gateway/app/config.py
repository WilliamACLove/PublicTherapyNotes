# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma4:12b-mlx"
    # M1.1a anonymization firewall
    local_providers: tuple[str, ...] = ("local",)
    cloud_model_tag_suffixes: tuple[str, ...] = (":cloud", "-cloud")
    spacy_model: str = "en_core_web_lg"
    # M1.1b Ollama Cloud provider
    ollama_cloud_api_key: str | None = None
    ollama_cloud_base_url: str = "https://ollama.com"
    ollama_cloud_model: str = "glm-5.2:cloud"
    # M1.1b-3 Anthropic (Claude) provider — Tier 4 (Standard cloud). Key-gated,
    # fail-closed: no key -> Tier 4 unavailable -> a claude-* request refuses
    # provider_unavailable before any egress. Direct api.anthropic.com only.
    anthropic_api_key: str | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_version: str = "2023-06-01"
    anthropic_max_tokens: int = 4096
    anthropic_model_prefixes: tuple[str, ...] = ("claude-",)
    # M1.1c.2 encrypted key persistence (optional). A Fernet master key persists
    # clinician-entered BYOK keys ENCRYPTED across restarts. No key -> in-memory
    # session-only store (safe default). The key is a DEPLOYMENT secret.
    gateway_encryption_key: str | None = None
    credential_store_path: str = "/data/credentials.enc"
    # The `loopback` provider is a TEST DOUBLE for the egress path: it reports
    # egress=true and tier 3 while performing no network call at all. Routable in
    # production it is a path that can write a positively FALSE egress claim into a
    # note's provenance, which the trust receipt then renders as fact. Off by default;
    # the gateway's own test suite turns it on. Nothing in `services/api` sends it.
    enable_loopback_provider: bool = False


settings = Settings()
