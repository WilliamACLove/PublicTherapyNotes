# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2a: the api transcribe proxy. Auth-gated; forwards the audio to the LOCAL transcription
service and returns its text; NEVER calls the gateway (audio-local boundary). respx mocks the
transcription service; a gateway mock asserts it is never hit."""
import io

import respx
from authhelper import make_authed_client
from fastapi.testclient import TestClient
from httpx import Response

from app.config import settings
from app.main import app


def make_unauthed_client(migrated_db) -> TestClient:
    """A TestClient with no session cookie — mirrors make_authed_client without the auth."""
    return TestClient(app)


def _audio():
    return {"audio": ("d.webm", io.BytesIO(b"RIFFfake"), "audio/webm")}


def test_transcribe_requires_auth(migrated_db):
    c = make_unauthed_client(migrated_db)
    assert c.post("/v1/transcribe", files=_audio()).status_code == 401


def test_transcribe_forwards_and_returns_text_without_touching_gateway(migrated_db):
    c = make_authed_client(migrated_db)
    with respx.mock:
        tx = respx.post(f"{settings.transcription_base_url}/v1/transcribe").mock(
            return_value=Response(200, json={"text": "hello world"})
        )
        gw = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=Response(200))
        r = c.post("/v1/transcribe", files=_audio())
    assert r.status_code == 200 and r.json()["text"] == "hello world"
    assert tx.called and not gw.called  # audio went to transcription, NEVER the gateway
