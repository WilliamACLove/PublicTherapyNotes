# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Anthropic (Claude) egress adapter (M1.1b-3).

A direct async HTTPS SSE stream to api.anthropic.com/v1/messages, authenticated with an
Anthropic API KEY via the `x-api-key` header (NOT Bearer) and `anthropic-version` — NEVER
via the local daemon. It receives only MASKED text (clean by construction) and yields
response chunks. Logs nothing (no prompt/response text). Raw httpx, not the anthropic SDK:
the gateway is a streaming egress proxy at the ADR-0002 boundary, uniform with the
OllamaCloudAdapter."""

import json
import logging
from collections.abc import AsyncIterator

import httpx

from app.config import settings
from app.credentials import resolve_key

logger = logging.getLogger(__name__)

# Bounded connect/write/pool; generous-but-finite read bound so a wedged/half-open
# connection cannot hang the worker forever, while allowing long streamed generations.
_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0)


class AnthropicRefusalError(RuntimeError):
    """Anthropic returned HTTP 200 with stop_reason 'refusal' (a safety decline). Raised so
    the handler surfaces an egress/generation error, never a false-green partial note."""


class AnthropicAdapter:
    async def stream(self, masked: str, model: str, scope: str = "") -> AsyncIterator[str]:
        payload = {
            "model": model,
            "max_tokens": settings.anthropic_max_tokens,
            "stream": True,
            "messages": [{"role": "user", "content": masked}],
        }
        headers = {
            "x-api-key": resolve_key("anthropic", scope),
            "anthropic-version": settings.anthropic_version,
            "content-type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as http, http.stream(
                "POST", f"{settings.anthropic_base_url}/v1/messages",
                json=payload, headers=headers,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        # SSE 'event:' lines, blank separators -> not our payload.
                        continue
                    data = line[len("data:"):].strip()
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        # Anthropic emits clean SSE, so this is defensive only: skip a
                        # malformed line rather than kill a long generation. Never log it.
                        continue
                    if not isinstance(obj, dict):
                        # Defensive: a valid-JSON non-dict line (e.g. a bare scalar)
                        # is not a real event -> skip it, don't kill the stream
                        # (parity with the JSONDecodeError skip above). Never log it.
                        continue
                    etype = obj.get("type")
                    if etype == "content_block_delta":
                        delta = obj.get("delta") or {}
                        if delta.get("type") == "text_delta":
                            chunk = delta.get("text", "")
                            if chunk:
                                yield chunk
                    elif etype == "message_delta":
                        if (obj.get("delta") or {}).get("stop_reason") == "refusal":
                            # A safety decline (HTTP 200) — surface honestly.
                            raise AnthropicRefusalError(
                                "Anthropic declined the request (stop_reason=refusal)"
                            )
                    elif etype == "message_stop":
                        break
                        # ping / message_start / content_block_start|stop -> ignored.
        except httpx.HTTPError as exc:
            # Never log prompt/response text (PHI-adjacent). Re-raise so the handler surfaces
            # an egress error rather than a silent partial success.
            logger.error("Anthropic request failed: %s from %s",
                         type(exc).__name__, settings.anthropic_base_url)
            raise
