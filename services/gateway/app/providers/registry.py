# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Adapter selection for the egress path (M1.1b).

Maps a (provider, resolved_tag) to the ProviderAdapter that will handle the cleared
payload, or None when the target is not available (e.g. cloud with no key) -> the caller
refuses `provider_unavailable`. A cloud tag / cloud provider ALWAYS resolves to the
direct-API OllamaCloudAdapter -- never the local daemon (the device-key landmine)."""

from dataclasses import dataclass

from app.anonymization.eligibility import is_anthropic_model, is_cloud_tagged
from app.config import settings
from app.credentials import resolve_key
from app.providers.anthropic import AnthropicAdapter
from app.providers.base import ProviderAdapter
from app.providers.ollama_cloud import OllamaCloudAdapter
from app.sink import loopback_sink


@dataclass
class AdapterChoice:
    adapter: ProviderAdapter
    provider: str  # X-TN-Provider label
    tier: int      # X-TN-Tier


def select_adapter(provider: str, resolved_tag: str, scope: str = "") -> AdapterChoice | None:
    """Called only on the egress path (resolves_to_egress already True). Keys are gated
    under `scope`: this user's BYOK key, else the global .env deployment fallback."""
    if provider == "loopback":
        # Test double: stands in for a cloud-tier egress sink (the leak gate drives it at tier 3).
        # Config-gated, OFF by default -- it claims egress=true and tier 3 while doing no network,
        # so in production it is a route that can write a false egress claim into provenance.
        # Disabled, it falls through to `provider_unavailable` like any other unavailable target.
        if settings.enable_loopback_provider:
            return AdapterChoice(loopback_sink, "loopback", 3)
        return None
    # Ollama Cloud: an explicit cloud provider, or ANY cloud-tagged model (the landmine) ->
    # the direct-API adapter, key-gated. Never the local daemon.
    if provider == "ollama_cloud" or is_cloud_tagged(resolved_tag):
        if resolve_key("ollama_cloud", scope):
            return AdapterChoice(OllamaCloudAdapter(), "ollama_cloud", 3)
        return None
    # Anthropic (Claude): an explicit anthropic provider, or ANY claude-* model (no cloud
    # suffix, so matched by prefix) -> the direct-API adapter, key-gated. Never the local
    # daemon (the landmine class, extended). Tier 4 (Standard cloud).
    if provider == "anthropic" or is_anthropic_model(resolved_tag):
        if resolve_key("anthropic", scope):
            return AdapterChoice(AnthropicAdapter(), "anthropic", 4)
        return None
    return None
