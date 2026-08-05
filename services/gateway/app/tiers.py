# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from enum import IntEnum

from app.credentials import resolve_key


class Tier(IntEnum):
    LOCAL = 1          # strongest / most private
    CLIENT_CLOUD = 2
    ENTERPRISE_ZDR = 3
    STANDARD_CLOUD = 4
    CONSUMER = 5       # weakest / least private

# In M0 only local inference exists.
AVAILABLE_TIERS: dict[int, str] = {1: "local"}


def available_tiers(scope: str = "") -> dict[int, str]:
    """Which tiers this build can serve for THIS user, right now. Tier 1 always; Tier 3
    (Ollama Cloud) / Tier 4 (Anthropic) only when this user's key OR the global .env
    fallback is set (key-gated, fail-closed)."""
    tiers = {1: "local"}
    if resolve_key("ollama_cloud", scope):
        tiers[3] = "ollama_cloud"
    if resolve_key("anthropic", scope):
        tiers[4] = "anthropic"
    return tiers


def tier_permitted(floor: int, tier: int) -> bool:
    """A floor of N permits Tier N and any stronger (lower-numbered) tier."""
    return tier <= floor

def resolve_local(floor: int) -> int:
    """Return the tier the local provider would serve, if the floor permits it."""
    if floor < 1 or floor > 5:
        raise ValueError(f"minimum_inference_tier must be 1..5, got {floor}")
    # Tier 1 (local) is the strongest; it satisfies every valid floor.
    return 1
