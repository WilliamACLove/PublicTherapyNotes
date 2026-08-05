# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Per-user data scoping (multi-user LAN sub-project B). Exclusive ownership rooted at
`Client.owner_id`; every other PHI entity scopes THROUGH its client. These three helpers
are the entire enforcement vocabulary — every data endpoint uses one. Cross-user access
returns 404 (existence hidden), never 403. No PHI is logged here."""

import uuid
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import Activity, Client, SessionRecording, User

if TYPE_CHECKING:
    from app.models import MindmapConnection, MindmapNode, MindmapReinforcement


def owned_clients_stmt(user: User, *, include_archived: bool = False) -> Select:
    """A SELECT over the user's own clients (for list endpoints).

    Archived clients are excluded by default. This is the ONLY listing seam — every other
    client access goes through owned_client_or_404, which is deliberately unchanged so an
    archived client's notes stay fully retrievable.
    """
    stmt = select(Client).where(Client.owner_id == user.id)
    if not include_archived:
        stmt = stmt.where(Client.archived_at.is_(None))
    return stmt


def owned_client_or_404(db: Session, user: User, client_id: uuid.UUID) -> Client:
    """The client iff it exists AND is owned by `user`; else 404."""
    obj = db.get(Client, client_id)
    if obj is None or obj.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "client not found")
    return obj


def owned_activity_or_404(db: Session, user: User, activity_id: uuid.UUID) -> Activity:
    """The activity iff it exists AND its client is owned by `user`; else 404."""
    obj = db.get(Activity, activity_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "activity not found")
    client = db.get(Client, obj.client_id)
    if client is None or client.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "activity not found")
    return obj


def owned_recording_or_404(db: Session, user: User, recording_id: uuid.UUID) -> "SessionRecording":
    """The recording iff its activity's client is owned by `user`; else 404 (no-leak)."""
    obj = db.get(SessionRecording, recording_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "recording not found")
    a = db.get(Activity, obj.activity_id)
    client = db.get(Client, a.client_id) if a is not None else None
    if client is None or client.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "recording not found")
    return obj


def owned_mindmap_node_or_404(db: Session, user: User, node_id: uuid.UUID) -> "MindmapNode":
    """The mindmap node iff it exists AND its client is owned by `user`; else 404.
    Local import of MindmapNode avoids any import cycle with app.models."""
    from app.models import MindmapNode

    obj = db.get(MindmapNode, node_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "node not found")
    client = db.get(Client, obj.client_id)
    if client is None or client.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "node not found")
    return obj


def owned_mindmap_connection_or_404(db: Session, user: User, connection_id: uuid.UUID) -> "MindmapConnection":
    """The connection iff it exists AND its (from) node's client is owned by `user`; else 404.
    Both endpoints share the same client in Slice 2, so scoping through from_node_id suffices."""
    from app.models import MindmapConnection, MindmapNode

    obj = db.get(MindmapConnection, connection_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "connection not found")
    node = db.get(MindmapNode, obj.from_node_id)
    if node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "connection not found")
    client = db.get(Client, node.client_id)
    if client is None or client.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "connection not found")
    return obj


def owned_mindmap_reinforcement_or_404(db: Session, user: User, reinforcement_id: uuid.UUID) -> "MindmapReinforcement":
    """The reinforcement iff it exists AND its target node's client is owned by `user`; else 404."""
    from app.models import MindmapNode, MindmapReinforcement

    obj = db.get(MindmapReinforcement, reinforcement_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reinforcement not found")
    node = db.get(MindmapNode, obj.target_node_id)
    if node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reinforcement not found")
    client = db.get(Client, node.client_id)
    if client is None or client.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reinforcement not found")
    return obj
