# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pytest

from app.tiers import AVAILABLE_TIERS, resolve_local, tier_permitted


def test_floor_permits_self_and_stronger():
    assert tier_permitted(floor=3, tier=1) is True   # stronger allowed
    assert tier_permitted(floor=3, tier=3) is True   # self allowed
    assert tier_permitted(floor=3, tier=4) is False  # weaker refused

def test_local_satisfies_every_floor():
    for floor in range(1, 6):
        assert resolve_local(floor) == 1

def test_invalid_floor_raises():
    with pytest.raises(ValueError):
        resolve_local(0)
    with pytest.raises(ValueError):
        resolve_local(6)

def test_only_local_available_in_m0():
    assert AVAILABLE_TIERS == {1: "local"}
