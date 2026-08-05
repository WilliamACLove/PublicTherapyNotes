# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The egress provider interface (M1.1b).

A ProviderAdapter is whatever actually handles a payload the firewall has already
cleared. It receives ONLY masked text (clean by construction) and yields response
chunks. The loopback double (tests) and the OllamaCloudAdapter (real HTTPS egress)
both implement it. The adapter is the observable egress boundary (ADR-0002)."""

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable


@runtime_checkable
class ProviderAdapter(Protocol):
    async def stream(self, masked: str, model: str, scope: str = "") -> AsyncIterator[str]:
        ...
