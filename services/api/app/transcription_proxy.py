# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""M2a: forward dictation audio to the LOCAL transcription service and return its text. This path
talks ONLY to the transcription service — never the gateway (the audio-local boundary). No audio or
transcript is persisted or logged here; the text is returned to the browser (capture-field input).
Auth-gated at include (main.py), consistent with every data route -- the handler doesn't need the
user identity (nothing here is owner-scoped or persisted), so unlike credentials/models it has no
inline Depends(current_user)."""
import logging

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["transcription"])
_TIMEOUT = httpx.Timeout(connect=5.0, read=120.0, write=30.0, pool=5.0)


@router.post("/v1/transcribe")
async def transcribe(audio: UploadFile = File(...)) -> dict:
    data = await audio.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "empty audio")
    files = {"audio": (audio.filename or "audio.webm", data, audio.content_type or "application/octet-stream")}
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.post(f"{settings.transcription_base_url}/v1/transcribe", files=files)
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.error("transcription service error status=%s", exc.response.status_code)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "transcription failed") from exc
    except httpx.RequestError as exc:
        logger.error("transcription service unreachable: %s", type(exc).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "transcription unavailable") from exc
    logger.info("transcribe proxied bytes=%d", len(data))  # counts only, never the transcript
    return resp.json()
