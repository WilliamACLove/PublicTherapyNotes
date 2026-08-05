# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2b-1 consent workflow (FR-CAP-7). The app records the THERAPIST'S logged attestation of
client consent (method + template version + attesting user) — honestly labeled; never presented
as the client's signature. Standing until revoked. `active_consent` is the single read path the
recording gate (app/recordings.py) uses: no affirmative consent record -> no recording."""
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_session
from app.models import AuditEvent, ClientConsent, User
from app.schemas import ConsentCreate, ConsentStatusOut
from app.scoping import owned_client_or_404

router = APIRouter(prefix="/v1/clients", tags=["consent"])

# Bumped ONLY when the consent template text changes. The template text itself lives in the web
# consent modal (web/src/lib/consent.ts) with a keep-in-sync comment pointing here.
CONSENT_TEMPLATE_VERSION = "2026-08-01.1"


def active_consent(db: Session, client_id: uuid.UUID) -> ClientConsent | None:
    """The client's standing consent record, or None. Revocation stamps revoked_at, so
    'active' == any row with revoked_at IS NULL (newest wins for display)."""
    return db.scalar(
        select(ClientConsent)
        .where(ClientConsent.client_id == client_id, ClientConsent.revoked_at.is_(None))
        .order_by(ClientConsent.attested_at.desc())
    )


def _status(row: ClientConsent | None) -> ConsentStatusOut:
    if row is None:
        return ConsentStatusOut(active=False)
    return ConsentStatusOut(
        active=True,
        method=row.method,
        template_version=row.template_version,
        attested_at=row.attested_at,
    )


@router.get("/{client_id}/consent", response_model=ConsentStatusOut)
def get_consent(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ConsentStatusOut:
    owned_client_or_404(db, user, client_id)
    return _status(active_consent(db, client_id))


@router.post("/{client_id}/consent", response_model=ConsentStatusOut, status_code=status.HTTP_201_CREATED)
def attest_consent(
    client_id: uuid.UUID,
    body: ConsentCreate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> ConsentStatusOut:
    owned_client_or_404(db, user, client_id)
    row = ClientConsent(
        client_id=client_id,
        method=body.method,
        template_version=CONSENT_TEMPLATE_VERSION,
        attested_by=user.id,
    )
    db.add(row)
    db.add(AuditEvent(action="consent_attested", target=str(client_id), actor=user.username))
    db.commit()
    db.refresh(row)
    return _status(row)


@router.post("/{client_id}/consent/revoke", response_model=ConsentStatusOut)
def revoke_consent(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> ConsentStatusOut:
    from sqlalchemy import func as sa_func

    owned_client_or_404(db, user, client_id)
    for row in db.scalars(
        select(ClientConsent).where(
            ClientConsent.client_id == client_id, ClientConsent.revoked_at.is_(None)
        )
    ):
        row.revoked_at = sa_func.now()
        db.add(row)
    db.add(AuditEvent(action="consent_revoked", target=str(client_id), actor=user.username))
    db.commit()
    return ConsentStatusOut(active=False)
