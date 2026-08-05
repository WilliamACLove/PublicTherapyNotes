# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Workspace-level session-source retention defaults.

These live on `app_user`, not in the browser: the existing settings store persists to
localStorage (web/src/lib/stores/settings.svelte.ts), which is fine for a default note format
but not for a preference that governs destruction of PHI inside sign(). A localStorage value
would be per-browser, invisible to the API, and silently different on another device.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_session
from app.models import User
from app.schemas import RetentionDefaults, RetentionDefaultsUpdate

router = APIRouter(prefix="/v1/retention", tags=["retention"])


@router.get("", response_model=RetentionDefaults)
def get_retention_defaults(user: User = Depends(current_user)) -> User:
    return user


@router.put("", response_model=RetentionDefaults)
def set_retention_defaults(
    body: RetentionDefaultsUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> User:
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:  # the workspace default is the terminal fallback — never None
            setattr(user, field, value)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
