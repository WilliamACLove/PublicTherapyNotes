# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_session
from app.generation.mindmap_frameworks import is_valid_framework
from app.models import AuditEvent, Client, SessionRecording, User
from app.retention import (
    SOURCE_KINDS,
    chain_activity_ids,
    client_source_summary,
    completed_activities,
    purge_therapist_source,
    purge_transcript_source,
)
from app.schemas import (
    ClientCreate,
    ClientOut,
    ClientProfileUpdate,
    ClientRetentionUpdate,
    ClientSourceSummary,
    MindmapFrameworkUpdate,
)
from app.scoping import owned_client_or_404, owned_clients_stmt

router = APIRouter(prefix="/v1/clients", tags=["clients"])


@router.post("", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(
    body: ClientCreate, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Client:
    obj = Client(**body.model_dump(), owner_id=user.id)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("", response_model=list[ClientOut])
def list_clients(
    include_archived: bool = False,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> list[Client]:
    return list(db.scalars(owned_clients_stmt(user, include_archived=include_archived)))


@router.get("/{client_id}", response_model=ClientOut)
def get_client(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Client:
    return owned_client_or_404(db, user, client_id)


@router.put("/{client_id}", response_model=ClientOut)
def update_client_profile(
    client_id: uuid.UUID, body: ClientProfileUpdate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> Client:
    obj = owned_client_or_404(db, user, client_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    db.commit()
    db.refresh(obj)
    return obj


@router.post("/{client_id}/archive", response_model=ClientOut)
def archive_client(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Client:
    """Hide this client from the working list. Destroys nothing — every signed note stays
    intact and retrievable, and retained session material stays retained."""
    obj = owned_client_or_404(db, user, client_id)
    obj.archived_at = datetime.now(UTC)
    db.add(obj)
    db.add(AuditEvent(action="archive_client", target=str(client_id), actor=user.username))
    db.commit()
    db.refresh(obj)
    return obj


@router.post("/{client_id}/unarchive", response_model=ClientOut)
def unarchive_client(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Client:
    obj = owned_client_or_404(db, user, client_id)
    obj.archived_at = None
    db.add(obj)
    db.add(AuditEvent(action="unarchive_client", target=str(client_id), actor=user.username))
    db.commit()
    db.refresh(obj)
    return obj


@router.put("/{client_id}/mindmap-framework", response_model=ClientOut)
def set_mindmap_framework(
    client_id: uuid.UUID, body: MindmapFrameworkUpdate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> Client:
    obj = owned_client_or_404(db, user, client_id)
    if not is_valid_framework(body.framework):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid framework")
    obj.mindmap_framework = body.framework
    db.commit()
    db.refresh(obj)
    return obj


@router.put("/{client_id}/retention", response_model=ClientOut)
def set_client_retention(
    client_id: uuid.UUID, body: ClientRetentionUpdate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> Client:
    """Override the workspace retention default for this client.

    `exclude_unset` matters here: an explicit `null` sets the column back to "inherit", while
    omitting the field leaves it as it was. Those are different intents.
    """
    obj = owned_client_or_404(db, user, client_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/{client_id}/source-summary", response_model=ClientSourceSummary)
def get_client_source_summary(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    """What session material this client's completed notes still hold. Read-only."""
    obj = owned_client_or_404(db, user, client_id)
    return client_source_summary(db, obj.id)


@router.delete("/{client_id}/source/{kind}", status_code=status.HTTP_204_NO_CONTENT)
def delete_client_source(
    client_id: uuid.UUID, kind: str,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> None:
    """Destroy one source kind across every completed note for this client.

    The parent spec §6's ONE sanctioned retroactive destruction: the only path that reaches
    notes signed under a different preference than the one in force now. It is deliberate and
    confirmed at the UI, never a side effect of flipping a toggle.

    The signed notes themselves are untouched — source material is destroyed, the clinical
    record never is.
    """
    if kind not in SOURCE_KINDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unknown source kind")
    obj = owned_client_or_404(db, user, client_id)
    rows = completed_activities(db, obj.id)
    if kind == "therapist_source":
        # NOT `[a.id for a in rows]` on its own (review Finding 1, 2026-07-28): `amend()`
        # copies the capture onto a fresh DRAFT child and flips the parent to "amended", so an
        # open draft amendment of a completed note holds a live copy of the capture but is
        # excluded by `completed_activities`'s status filter — it would never reach
        # `purge_therapist_source` and would keep serving the capture (including through the
        # "what the AI saw" audit trail) after "delete all" reported success. The per-note
        # delete route does not have this hole because `chain_activity_ids` carries no status
        # filter of its own; taking the union of chains over the completed rows gives bulk
        # delete that same reach, deduplicated across rows that share a chain.
        #
        # This is deliberately NOT every activity for the client: a STANDALONE draft — one
        # that is not part of any completed note's chain — must stay untouched here. Its
        # source is still feeding generation, verification and the safety scan, and bulk
        # delete only ever reaches material behind a COMPLETED note (`completed_activities`
        # above) — a standalone draft has no completed note to attach to, so it appears in no
        # completed row's chain and is never added to `ids` below. (Its own source is still
        # deletable, on demand, one note at a time, via the per-note delete route.)
        ids: set[uuid.UUID] = set()
        for a in rows:
            ids.update(chain_activity_ids(db, a))
        purge_therapist_source(db, list(ids), outcome="deleted_on_demand")
    else:
        for a in rows:
            rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == a.id))
            if rec is None:
                continue
            # Same fail-loud invariant the per-note route enforces (activities.py, Finding 5 of
            # the 2026-07-28 review), stated here too because this is the path that lacked it
            # (2026-07-29 review, Minor 7): a recording can only exist because approve_recording
            # set transcript_derived, and if that ever drifted, purge_transcript_source's guard
            # would silently skip stamping while the delete below destroys the recording and its
            # segments for real — a real deletion the panel would keep reporting as "kept".
            if not a.transcript_derived:
                raise RuntimeError(
                    f"activity {a.id} holds a recording but is not transcript_derived — "
                    "purge_transcript_source would not stamp this deletion"
                )
            db.delete(rec)
            purge_transcript_source(db, a, outcome="deleted_on_demand")
    db.add(AuditEvent(action=f"delete_client_source:{kind}", target=str(client_id), actor=user.username))
    db.commit()

