# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""generate() stamps the logged-in user's id as X-TN-User-Scope on every gateway inference
(the two silent Pass-1 analyses, the Pass-2 synthesis, the Stage-3 grounding judge, and the
safety-model pass), so cloud key resolution is the caller's own. The C analog, at the api's
generation entrypoint, of the gateway isolation gate."""

import uuid

import respx
from conftest import _env
from fastapi.testclient import TestClient

from app.auth import COOKIE_NAME, create_session, hash_password
from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import User


def _authed_client_with_uid(migrated_db) -> tuple[TestClient, str]:
    """Like authhelper.make_authed_client, but also returns the user's id (str) so the
    test can assert the scope header stamped on every gateway call matches it."""
    with SessionLocal() as db:
        u = User(username=f"gen-{uuid.uuid4().hex[:12]}", password_hash=hash_password("pw"))
        db.add(u)
        db.commit()
        uid = str(u.id)
        token = create_session(db, u)
    c = TestClient(app)
    c.cookies.set(COOKIE_NAME, token)
    return c, uid


@respx.mock
def test_generate_stamps_logged_in_user_scope_on_every_infer_call(migrated_db, monkeypatch):
    # Force the judge + safety-model passes ON so all three gateway-bound call sites fire.
    monkeypatch.setattr(settings, "verification_judge_enabled", True)
    monkeypatch.setattr(settings, "safety_model_enabled", True)

    c, uid = _authed_client_with_uid(migrated_db)
    cid = c.post("/v1/clients", json={"identifier": "SCOPE-1", "name": "Scope Test"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "Client stated she wants to die.", "session_date": "2026-07-01",
                   "location": "In-Person"},
    }).json()["id"]

    # Note attributes an unresolved claim ("passive ideation" never appears in the source),
    # so verify_spans cannot resolve it deterministically and must fall through to the judge.
    note = ("**Problem**\nClient reported passive ideation.\n**Intervention**\nx\n"
            "**Response**\nx\n**Plan**\nx")
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
        _env("m"),                              # Pass-1 modalities
        _env("e"),                              # Pass-1 engagement
        _env(note),                              # Pass-2 synthesis
        _env("VERDICT: no\nCONFIDENCE: high"),   # Stage-3 grounding judge
        _env("NONE"),                            # safety-model pass
    ])

    with c.stream("POST", f"/v1/activities/{aid}/generate") as r:
        "".join(r.iter_text())

    assert len(route.calls) == 5, "expected 2 analyses + 1 synthesis + 1 judge + 1 safety-model call"
    for call in route.calls:
        assert call.request.headers.get("X-TN-User-Scope") == uid
