# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json
import os
import uuid

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://therapynotes:therapynotes@localhost:5432/therapynotes_test",
)

# Set this at module import time (before pytest collects any test modules) so that
# app.config.settings / app.db.engine — both singletons created at import time —
# bind to the test database rather than the default DATABASE_URL. conftest.py is
# imported by pytest before test modules are collected, so this runs early enough.
os.environ["DATABASE_URL"] = DB_URL


def _env(text, headers=None):
    """Wrap plain text into a /v1/infer NDJSON envelope (local-shape: null meta) for respx mocks.
    Shared helper (was copy-pasted per test module) — `from conftest import _env`."""
    body = "".join(json.dumps(o) + "\n" for o in (
        {"type": "meta", "masked_prompt": None},
        {"type": "chunk", "text": text},
        {"type": "meta", "raw_response": None, "substitutions": []},
    ))
    return httpx.Response(200, text=body, headers=headers)


@pytest.fixture(scope="session")
def migrated_db():
    os.environ["DATABASE_URL"] = DB_URL
    # ensure a clean schema
    eng = create_engine(DB_URL)
    with eng.connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        c.commit()
    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", "app/migrations")
    command.upgrade(cfg, "head")
    return DB_URL


@pytest.fixture
def client(migrated_db):
    """A TestClient carrying a valid session cookie for a freshly-provisioned user (auth
    here is cookie-based, not header-based — see app/auth.py — so this is the `client`
    fixture other test modules reach for)."""
    from authhelper import make_authed_client
    return make_authed_client(migrated_db)


@pytest.fixture
def auth_headers():
    """Auth in this app is an HttpOnly session cookie (set on the `client` fixture above),
    not a header — this fixture exists only so tests can use a uniform
    `client.post(url, headers=auth_headers)` call shape without adding anything."""
    return {}


@pytest.fixture
def a_draft_with_audit(client):
    """A draft activity, owned by `client`'s user, with model_audit pre-populated —
    exercises the Sign purge without needing a live gateway/generate() call."""
    from app.db import SessionLocal
    from app.models import Activity

    cid = client.post("/v1/clients", json={"identifier": "AUDIT-FIXTURE"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.model_audit = [{
            "label": "synthesis", "egress": False, "provider": "local", "tier": 1,
            "sent": "x", "response": "y",
        }]
        s.commit()
    return aid


@pytest.fixture
def a_plain_draft(client):
    """A draft activity with no model_audit — for DELETE-a-draft tests."""
    cid = client.post("/v1/clients", json={"identifier": "DEL-DRAFT"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    return aid


@pytest.fixture
def a_draft_with_children(client):
    """A draft activity with a QuotationVerification and a SafetyDetection row attached —
    for DELETE cascade tests (proves FK ondelete=CASCADE actually fires)."""
    from app.db import SessionLocal
    from app.models import QuotationVerification, SafetyDetection

    cid = client.post("/v1/clients", json={"identifier": "DEL-CASCADE"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    with SessionLocal() as s:
        s.add(QuotationVerification(
            activity_id=uuid.UUID(aid), claim_text="client said X", source_ref="t=00:01",
            stage="exact", result="verified",
        ))
        s.add(SafetyDetection(
            activity_id=uuid.UUID(aid), category="self_harm", span_text="verbatim span",
            detected_by="lexicon",
        ))
        s.commit()
    return aid


@pytest.fixture
def a_signed_activity(client):
    """A signed activity, owned by `client`'s user — DELETE on it must 409."""
    cid = client.post("/v1/clients", json={"identifier": "DEL-SIGNED"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    client.post(f"/v1/activities/{aid}/sign")
    return aid


@pytest.fixture
def other_users_draft(migrated_db):
    """A draft activity owned by a DIFFERENT user than the `client` fixture —
    DELETE against it from `client` must 404 (existence hidden), never touch it."""
    from authhelper import make_authed_client

    other = make_authed_client(migrated_db)
    cid = other.post("/v1/clients", json={"identifier": "OTHER-DRAFT"}).json()["id"]
    aid = other.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "hi"},
    }).json()["id"]
    return aid
