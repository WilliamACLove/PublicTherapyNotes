# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Egress decisions for the anonymization firewall (M1.1a).

Two independent questions:
  1. Would serving this request LEAVE the device? -> resolves_to_egress()
     Keyed on the RESOLVED MODEL TAG, not the provider string (the :cloud-tag
     landmine): a :cloud tag on a nominally-local provider is still egress.
  2. Once on the egress path, is this activity ELIGIBLE to egress? -> egress_decision()
     Audio-derived types are Tier-1-pinned (never eligible); the per-activity
     minimum_inference_tier floor must permit a non-local tier."""

from dataclasses import dataclass

from app.config import settings

# Audio/transcript-derived activities never leave the device, even de-identified
# (ADR-0006). The strongest source stays local by policy, not by anonymization confidence.
TIER_PINNED_TYPES: frozenset[str] = frozenset({"recorded_session"})


def is_cloud_tagged(model_tag: str) -> bool:
    """True if the model tag denotes cloud egress (matches a configured cloud suffix)."""
    return any(model_tag.endswith(suffix) for suffix in settings.cloud_model_tag_suffixes)


def is_anthropic_model(model_tag: str) -> bool:
    """True if the model tag denotes an Anthropic (Claude) model -> direct-API egress.

    The second egress matcher, the exact analog of is_cloud_tagged: stateless,
    gateway-side. Anthropic models carry NO cloud suffix (they are claude-*), so a
    prefix matcher is needed alongside the suffix matcher."""
    return any(model_tag.startswith(prefix) for prefix in settings.anthropic_model_prefixes)


def resolves_to_egress(provider: str, model_tag: str) -> bool:
    """True when serving this request would leave the device."""
    if provider not in settings.local_providers:
        return True
    return is_cloud_tagged(model_tag) or is_anthropic_model(model_tag)


@dataclass(frozen=True)
class EgressDecision:
    eligible: bool
    reason: str | None  # None if eligible; else 'ineligible_type' | 'tier_floor'


def egress_decision(activity_type: str | None, min_tier: int) -> EgressDecision:
    """Eligibility for a request already known to be on the egress path.

    Tier semantics (see tiers.py): a floor of N permits Tier N and any stronger
    (lower-numbered) tier; Tier 1 (local) is strongest. So min_tier == 1 permits
    ONLY local -> egress is not permitted; min_tier >= 2 permits a weaker (cloud) tier."""
    if activity_type in TIER_PINNED_TYPES:
        return EgressDecision(False, "ineligible_type")
    if min_tier < 2:
        return EgressDecision(False, "tier_floor")
    return EgressDecision(True, None)
