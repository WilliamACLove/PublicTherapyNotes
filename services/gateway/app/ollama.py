# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json
import logging
from collections.abc import AsyncIterator

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# Connect/write/pool must be bounded so a hung/unreachable Ollama fails fast;
# read stays unbounded because streaming generations are legitimately long.
_TIMEOUT = httpx.Timeout(connect=10.0, read=None, write=10.0, pool=10.0)

_ERROR_MARKER = (
    "\n[error: local model unavailable — check that Ollama is running and the model is pulled]"
)


async def stream_generate(prompt: str, model: str | None = None) -> AsyncIterator[str]:
    """Stream tokens from Ollama's /api/generate (NDJSON). `model` overrides the
    configured local default when supplied (per-request model choice, M1.1b-2)."""
    payload = {"model": model or settings.ollama_model, "prompt": prompt, "stream": True}
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http, http.stream(
            "POST", f"{settings.ollama_base_url}/api/generate", json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                obj = json.loads(line)
                chunk = obj.get("response", "")
                if chunk:
                    yield chunk
                if obj.get("done"):
                    break
    except httpx.HTTPStatusError as exc:
        # Never log prompt/response text (PHI) — only exception type/status + base URL.
        logger.error(
            "Ollama request failed: HTTP %s from %s",
            exc.response.status_code,
            settings.ollama_base_url,
        )
        yield _ERROR_MARKER
    except httpx.RequestError as exc:
        logger.error(
            "Ollama request failed: %s while contacting %s",
            type(exc).__name__,
            settings.ollama_base_url,
        )
        yield _ERROR_MARKER
