# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Gateway test rig.

The `loopback` provider is the test double the egress path is driven through -- the
release-blocking leak gate inspects the exact bytes it receives. It ships DISABLED
(`enable_loopback_provider = False`) because in production it is a route that reports
egress=true and tier 3 while making no network call, and the trust receipt renders
provenance as fact. The suite turns it on here, in one place.

Tests that assert the production default must not read this process-wide singleton --
they would be asserting the rig. `test_loopback_is_disabled_by_default` constructs a
fresh `Settings()` for exactly that reason."""

import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def _enable_loopback_provider(monkeypatch):
    monkeypatch.setattr(settings, "enable_loopback_provider", True)
