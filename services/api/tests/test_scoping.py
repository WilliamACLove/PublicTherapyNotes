# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid

import pytest
from fastapi import HTTPException

from app import scoping
from app.db import SessionLocal
from app.models import Activity, Client, User


def _seed(db, username):
    u = User(username=username, password_hash="x")
    db.add(u)
    db.flush()
    return u


def test_owned_client_or_404_returns_owned(migrated_db):
    with SessionLocal() as db:
        u = _seed(db, "sc-owner-1")
        c = Client(identifier="SC-1", owner_id=u.id)
        db.add(c)
        db.commit()
        got = scoping.owned_client_or_404(db, u, c.id)
        assert got.id == c.id


def test_owned_client_or_404_404s_other_owner(migrated_db):
    with SessionLocal() as db:
        u1 = _seed(db, "sc-owner-2")
        u2 = _seed(db, "sc-owner-3")
        c = Client(identifier="SC-2", owner_id=u1.id)
        db.add(c)
        db.commit()
        with pytest.raises(HTTPException) as ei:
            scoping.owned_client_or_404(db, u2, c.id)
        assert ei.value.status_code == 404


def test_owned_client_or_404_404s_missing(migrated_db):
    with SessionLocal() as db:
        u = _seed(db, "sc-owner-4")
        db.commit()
        with pytest.raises(HTTPException) as ei:
            scoping.owned_client_or_404(db, u, uuid.uuid4())
        assert ei.value.status_code == 404


def test_owned_activity_or_404_scopes_through_client(migrated_db):
    with SessionLocal() as db:
        u1 = _seed(db, "sc-owner-5")
        u2 = _seed(db, "sc-owner-6")
        c = Client(identifier="SC-3", owner_id=u1.id)
        db.add(c)
        db.flush()
        a = Activity(client_id=c.id, type="session_note", status="draft")
        db.add(a)
        db.commit()
        assert scoping.owned_activity_or_404(db, u1, a.id).id == a.id
        with pytest.raises(HTTPException) as ei:
            scoping.owned_activity_or_404(db, u2, a.id)
        assert ei.value.status_code == 404


def test_owned_clients_stmt_yields_only_users_clients(migrated_db):
    with SessionLocal() as db:
        u1 = _seed(db, "sc-owner-7")
        u2 = _seed(db, "sc-owner-8")
        db.add_all([Client(identifier="SC-A", owner_id=u1.id),
                    Client(identifier="SC-B", owner_id=u2.id)])
        db.commit()
        ids = {c.identifier for c in db.scalars(scoping.owned_clients_stmt(u1))}
        assert ids == {"SC-A"}
