# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Provider-agnostic cloud-credential relay.

Forwards a clinician-entered cloud credential to the gateway (the sole egress, ADR-0002).
The api never reaches a provider directly and names no provider in source: the `provider`
id is the client's runtime data (an id the gateway advertised via /v1/models), not a literal
here -- so test_boundary.py stays green. Write-only: there is NO GET, and a key is never
returned to the browser. The key value is never logged."""

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import current_user
from app.config import settings
from app.models import User

router = APIRouter(tags=["credentials"])
logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)


class CredentialIn(BaseModel):
    provider: str = Field(min_length=1)
    key: str = Field(min_length=1)


@router.post("/v1/credentials")
async def set_credential(body: CredentialIn, user: User = Depends(current_user)) -> dict:
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.post(
                f"{settings.gateway_base_url}/v1/credentials",
                json={"provider": body.provider, "key": body.key},
                headers={"X-TN-User-Scope": str(user.id)},
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("credential relay failed: %s", type(exc).__name__)  # exc type only, no key
        raise HTTPException(status_code=502, detail="credential store unavailable") from exc
    return {"provider": body.provider, "status": "set"}


@router.delete("/v1/credentials/{provider}")
async def clear_credential(provider: str, user: User = Depends(current_user)) -> dict:
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.delete(
                f"{settings.gateway_base_url}/v1/credentials/{provider}",
                headers={"X-TN-User-Scope": str(user.id)},
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("credential clear relay failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="credential store unavailable") from exc
    return {"provider": provider, "status": "cleared"}
