# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.anonymization.eligibility import (
    TIER_PINNED_TYPES,
    EgressDecision,
    egress_decision,
    is_anthropic_model,
    resolves_to_egress,
)


def test_local_provider_local_tag_is_not_egress():
    assert resolves_to_egress("local", "gemma4:12b-mlx") is False


def test_non_local_provider_is_egress():
    assert resolves_to_egress("anthropic", "claude-sonnet-5") is True


def test_local_provider_cloud_tag_is_egress_the_landmine():
    # provider says "local" but the resolved tag is a :cloud tag -> real egress.
    assert resolves_to_egress("local", "gpt-oss:120b-cloud") is True


def test_local_provider_colon_cloud_tag_is_also_egress():
    # Robust to both real Ollama cloud tag forms: "...-cloud" and "...:cloud".
    assert resolves_to_egress("local", "some-model:cloud") is True


def test_recorded_session_is_never_eligible():
    d = egress_decision("recorded_session", min_tier=5)
    assert d == EgressDecision(eligible=False, reason="ineligible_type")
    assert "recorded_session" in TIER_PINNED_TYPES


def test_tier_floor_local_only_refuses_egress():
    # min_tier == 1 permits only Tier 1 (local); egress is not permitted.
    assert egress_decision("session_note", min_tier=1) == EgressDecision(False, "tier_floor")


def test_permissive_floor_allows_egress():
    assert egress_decision("session_note", min_tier=3) == EgressDecision(True, None)


def test_is_anthropic_model_matches_claude_prefix_only():
    assert is_anthropic_model("claude-opus-4-8")
    assert is_anthropic_model("claude-sonnet-5")
    assert is_anthropic_model("claude-haiku-4-5")
    assert not is_anthropic_model("gemma4:12b-mlx")
    assert not is_anthropic_model("gpt-oss:120b-cloud")   # a cloud SUFFIX, not claude
    assert not is_anthropic_model("not-claude-really")     # prefix only, not substring


def test_local_provider_claude_tag_is_egress_the_anthropic_landmine():
    # provider says "local" but the resolved tag is a claude-* model -> real egress.
    # claude models carry NO cloud suffix, so this must be caught by the prefix matcher.
    assert resolves_to_egress("local", "claude-opus-4-8") is True
