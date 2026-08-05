# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Read-only deployment-capability flags for the in-app About & Privacy docs.

Exposes ONLY booleans about how this deployment is configured -- never a secret,
key, or PHI -- so the privacy docs can report the LIVE protection status (e.g.
whether PHI is encrypted at rest) instead of a static claim. Auth-gated at include
(main.py), consistent with every data route. Names no provider (boundary-clean)."""

from fastapi import APIRouter

from app.crypto import phi_encryption_enabled

router = APIRouter(tags=["status"])


@router.get("/v1/status")
def deployment_status() -> dict:
    return {"phi_encryption_at_rest": phi_encryption_enabled()}
