# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""In-process loopback sink (M1.1a) — stands in for a cloud provider WITHOUT any
network. It echoes the payload it receives and RECORDS the exact bytes that crossed
the egress boundary, so the leak-case gate can assert nothing identifying left the
device. Real providers (Ollama Cloud, then Anthropic) replace this in M1.1b behind
the same interface."""

from collections.abc import AsyncIterator


class LoopbackSink:
    """In-process ProviderAdapter double (M1.1b). Records the exact bytes that crossed the
    egress boundary so the leak-case gate can assert nothing identifying left, and echoes
    the payload back as the 'response'. No network. Replaced by real adapters in production."""

    def __init__(self) -> None:
        self.received: list[str] = []

    def reset(self) -> None:
        self.received = []

    async def stream(self, masked: str, model: str, scope: str = "") -> AsyncIterator[str]:
        # `model`/`scope` satisfy the ProviderAdapter interface; the leak-gate double does
        # no network and simply echoes, so it ignores both.
        self.received.append(masked)
        for token in masked.split(" "):
            yield token + " "


loopback_sink = LoopbackSink()
