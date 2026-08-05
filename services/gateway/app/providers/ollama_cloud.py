# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Ollama Cloud egress adapter (M1.1b).

The real egress boundary: a direct async HTTPS stream to ollama.com authenticated with
an Ollama Cloud API KEY (Bearer) -- NOT a device key, and NEVER via the local daemon.
It receives only MASKED text (clean by construction) and yields response chunks. Logs
nothing (no prompt/response text)."""

import json
import logging
from collections.abc import AsyncIterator

import httpx

from app.config import settings
from app.credentials import resolve_key

logger = logging.getLogger(__name__)

# Bounded connect/write/pool; generous-but-finite read bound so a wedged/half-open
# cloud connection cannot hang the worker forever, while still allowing legitimately
# long streamed generations.
_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0)


class OllamaCloudAdapter:
    async def stream(self, masked: str, model: str, scope: str = "") -> AsyncIterator[str]:
        payload = {"model": model, "prompt": masked, "stream": True}
        headers = {"Authorization": f"Bearer {resolve_key('ollama_cloud', scope)}"}
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as http, http.stream(
                "POST", f"{settings.ollama_cloud_base_url}/api/generate",
                json=payload, headers=headers,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        # Ollama emits clean NDJSON, so this is defensive only:
                        # skip a malformed line rather than let it kill a long
                        # generation. Never log the line (PHI-adjacent).
                        continue
                    if not isinstance(obj, dict):
                        # Defensive: a valid-JSON non-dict line (e.g. a bare scalar)
                        # is not a real event -> skip it, don't kill the stream
                        # (parity with the JSONDecodeError skip above). Never log it.
                        continue
                    chunk = obj.get("response", "")
                    if chunk:
                        yield chunk
                    if obj.get("done"):
                        break
        except httpx.HTTPError as exc:
            # Never log prompt/response text (would be PHI-adjacent). Re-raise so the
            # handler surfaces an egress error rather than a silent partial success.
            logger.error("Ollama Cloud request failed: %s from %s",
                         type(exc).__name__, settings.ollama_cloud_base_url)
            raise
