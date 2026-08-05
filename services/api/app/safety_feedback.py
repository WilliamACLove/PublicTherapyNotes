# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Therapist safety-feedback capture + maintainer export (M1d.3).

Over-call (false positive) and under-call (missed statement) signals on safety
detections, persisted for CURATED maintainer review. NOTHING here is read by
`app.generation.safety` — feedback can only be exported and applied by hand under the
P0-2 recall gate (the never-auto-suppress rule). The write endpoint never touches a
detection's acknowledged state, so the sign gate is unaffected."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_session
from app.generation.safety import CATEGORIES
from app.models import Activity, Client, SafetyDetection, SafetyFeedback, User
from app.scoping import owned_activity_or_404

# No logging in this module by design: span_text (and any note/source text) is PHI and is
# never logged. Add logging only for non-PHI fields (ids/kind) if ever needed.
router = APIRouter(tags=["safety-feedback"])


class SafetyFeedbackIn(BaseModel):
    kind: Literal["over_call", "under_call"]
    detection_id: uuid.UUID | None = None
    span_text: str | None = None
    category: str | None = None
    created_by: str | None = None


class SafetyFeedbackOut(BaseModel):
    id: uuid.UUID
    activity_id: uuid.UUID
    kind: str
    detection_id: uuid.UUID | None
    span_text: str
    category: str | None
    created_at: datetime
    created_by: str | None
    model_config = {"from_attributes": True}


@router.post("/v1/activities/{activity_id}/safety/feedback",
             response_model=SafetyFeedbackOut, status_code=status.HTTP_201_CREATED)
def report_feedback(activity_id: uuid.UUID, body: SafetyFeedbackIn,
                    user: User = Depends(current_user),
                    db: Session = Depends(get_session)) -> SafetyFeedback:
    if body.category is not None and body.category not in CATEGORIES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unknown safety category")
    owned_activity_or_404(db, user, activity_id)

    if body.kind == "over_call":
        if body.detection_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "over_call requires detection_id")
        det = db.get(SafetyDetection, body.detection_id)
        if det is None or det.activity_id != activity_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "safety detection not found")
        # Snapshot span_text/category so the export needs no join (query self-containment); the row is CASCADE-deleted with its detection, so no orphaned PHI. Never reads/writes
        # det.acknowledged — the sign gate is untouched.
        fb = SafetyFeedback(activity_id=activity_id, kind="over_call", detection_id=det.id,
                            span_text=det.span_text, category=det.category,
                            created_by=body.created_by or "local-user")
    else:  # under_call
        if not (body.span_text and body.span_text.strip()):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "under_call requires span_text")
        fb = SafetyFeedback(activity_id=activity_id, kind="under_call", detection_id=None,
                            span_text=body.span_text.strip(), category=body.category,
                            created_by=body.created_by or "local-user")
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb


@router.get("/v1/safety/feedback", response_model=list[SafetyFeedbackOut])
def export_feedback(
    kind: Literal["over_call", "under_call"] | None = None,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> list[SafetyFeedback]:
    # Owner-scoped: only feedback on the caller's own clients' activities.
    q = (
        select(SafetyFeedback)
        .join(Activity, SafetyFeedback.activity_id == Activity.id)
        .join(Client, Activity.client_id == Client.id)
        .where(Client.owner_id == user.id)
        .order_by(SafetyFeedback.created_at.desc())
    )
    if kind is not None:
        q = q.where(SafetyFeedback.kind == kind)
    return list(db.scalars(q).all())
