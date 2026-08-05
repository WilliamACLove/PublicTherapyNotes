# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid

from fastapi.testclient import TestClient

from app.auth import COOKIE_NAME, create_session, hash_password
from app.db import SessionLocal
from app.main import app
from app.models import User


def make_authed_client(migrated_db) -> TestClient:
    """A TestClient carrying a valid session cookie for a freshly-provisioned user.
    Each call uses a unique username so tests don't collide in the shared session-scoped DB."""
    with SessionLocal() as db:
        u = User(username=f"tester-{uuid.uuid4().hex[:12]}", password_hash=hash_password("pw"))
        db.add(u)
        db.commit()
        token = create_session(db, u)
    c = TestClient(app)
    c.cookies.set(COOKIE_NAME, token)
    return c
