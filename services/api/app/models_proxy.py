# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Provider-agnostic model-catalog proxy.

Forwards the gateway's model catalog to the web picker. The api never reaches a provider
directly (the gateway is the sole egress, ADR-0002) and names no provider in source: the
group labels in the body are the gateway's runtime data, not literals here — so
test_boundary.py stays green. Read-only; fail-soft."""

import logging

import httpx
from fastapi import APIRouter, Depends

from app.auth import current_user
from app.config import settings
from app.models import User

router = APIRouter(tags=["models"])
logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)


@router.get("/v1/models")
async def list_models(user: User = Depends(current_user)) -> dict:
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(
                f"{settings.gateway_base_url}/v1/models",
                headers={"X-TN-User-Scope": str(user.id)},
            )
            resp.raise_for_status()
            return resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("model catalog proxy failed: %s", type(exc).__name__)
        return {"providers": []}
