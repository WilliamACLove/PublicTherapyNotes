# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Model discovery (read-only catalog, no egress).

Enumerates the Ollama models this deployment can offer by reading the LOCAL daemon's
`/api/tags` (a localhost call — not an inference request, nothing leaves the device),
and splits them into provider groups with the SAME `is_cloud_tagged` helper the egress
router uses, so discovery and routing cannot disagree. Cloud egress still goes direct
via the API key; this only reads the local daemon's tag catalog. Fail-soft: a daemon
error yields empty groups, never a 500."""

import logging

import httpx

from app.anonymization.eligibility import is_cloud_tagged
from app.config import settings
from app.credentials import credential_persistence_enabled, key_source, resolve_key

logger = logging.getLogger(__name__)

# A fast local call — bounded on every phase (unlike streaming generation, the read is short).
_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)


def _is_embedding(name: str) -> bool:
    # Heuristic: /api/tags carries no capability flag; drop the obvious embedding models
    # so the generation picker isn't cluttered. A precise /api/show capability probe is a
    # future refinement (see the spec). Over-showing a bad pick just fails at generation.
    return "embed" in name.lower()


async def _anthropic_models(scope: str = "") -> list[dict]:
    """Enumerate Claude models from the DIRECT Anthropic catalog (GET /v1/models).

    Key-gated: no key -> [] and NO network call (discovery stays localhost-only until a
    key is configured). Fail-soft: any HTTP error / malformed / valid-but-non-dict body
    -> []. A catalog read ONLY -- no PHI, no prompt, never the firewall/egress path."""
    key = resolve_key("anthropic", scope)
    if not key:
        return []
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(
                f"{settings.anthropic_base_url}/v1/models",
                headers={"x-api-key": key,
                         "anthropic-version": settings.anthropic_version},
            )
            resp.raise_for_status()
            body = resp.json()
            data = body.get("data", []) if isinstance(body, dict) else []
    except (httpx.HTTPError, ValueError) as exc:
        # ValueError covers a malformed JSON body. Never log the body (PHI hygiene, uniform policy).
        logger.error("anthropic model discovery failed: %s from %s",
                     type(exc).__name__, settings.anthropic_base_url)
        return []
    out: list[dict] = []
    for m in data:
        if not isinstance(m, dict):
            continue
        mid = m.get("id")
        if not mid:
            continue
        # Pure pass-through: preserve the API's (newest-first) order; use its display_name.
        out.append({"id": mid, "display_name": m.get("display_name") or mid})
    return out


async def list_models(scope: str = "") -> dict:
    models: list[dict] = []
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(f"{settings.ollama_base_url}/api/tags")
            resp.raise_for_status()
            body = resp.json()
            # Fail-soft even against a valid-but-non-dict JSON body (a bare list/string
            # would AttributeError on .get, which is outside the caught tuple below).
            models = body.get("models", []) if isinstance(body, dict) else []
    except (httpx.HTTPError, ValueError) as exc:
        # ValueError covers a malformed JSON body (json.JSONDecodeError). Never log the body.
        logger.error("model discovery failed: %s from %s", type(exc).__name__, settings.ollama_base_url)
        models = []

    local: list[dict] = []
    cloud: list[dict] = []
    for m in models:
        name = m.get("name")
        if not name or _is_embedding(name):
            continue
        entry = {"id": name, "size": m.get("size", 0)}
        (cloud if is_cloud_tagged(name) else local).append(entry)

    anthropic = await _anthropic_models(scope)
    return {
        "credential_persistence": credential_persistence_enabled(),
        "providers": [
            {"provider": "local", "tier": 1, "available": True,
             "key_source": key_source("local", scope), "models": local},
            {"provider": "ollama_cloud", "tier": 3,
             "available": bool(resolve_key("ollama_cloud", scope)),
             "key_source": key_source("ollama_cloud", scope), "models": cloud},
            {"provider": "anthropic", "tier": 4,
             "available": bool(resolve_key("anthropic", scope)),
             "key_source": key_source("anthropic", scope), "models": anthropic},
        ],
    }
