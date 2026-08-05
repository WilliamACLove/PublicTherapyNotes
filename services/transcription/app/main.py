# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""M2a/M2b-1: local speech-to-text. faster-whisper runs OFFLINE (HF_HUB_OFFLINE=1 + a model baked
into the image). Audio is held in a temp file that is deleted in a finally — NEVER persisted, never
logged, and this service makes no outbound network calls (audio never leaves the device).
M2b-1: the model call runs in a worker thread (a 50-minute session must not block the event loop),
uploads are size-capped, and ?segments=true returns timestamped segments for the review UI."""
import contextlib
import logging
import os
import tempfile
import threading

import anyio
from fastapi import FastAPI, File, HTTPException, UploadFile

logger = logging.getLogger(__name__)
app = FastAPI(title="TherapyNotes Transcription")

MODEL_NAME = os.environ.get("WHISPER_MODEL", "base.en")
MODEL_DIR = os.environ.get("WHISPER_MODEL_DIR", "/models")
MAX_AUDIO_BYTES = int(os.environ.get("MAX_AUDIO_BYTES", str(200 * 1024 * 1024)))  # a whole session fits well under this

_model = None
_model_lock = threading.Lock()


def _get_model():
    """Lazily load the model (lock: concurrent first requests must not double-load). The import
    is deferred (not at module top) so unit tests that monkeypatch `_get_model` can import this
    module WITHOUT faster-whisper installed."""
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            _model = WhisperModel(MODEL_NAME, download_root=MODEL_DIR, device="cpu", compute_type="int8")
        return _model


def _run_transcribe(path: str) -> list:
    """Runs IN the worker thread. faster-whisper returns a lazy generator — the actual compute
    happens during iteration, so it MUST be materialized here, not on the event loop."""
    segments, _info = _get_model().transcribe(path)
    return list(segments)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "transcription", "model": MODEL_NAME}


@app.post("/v1/transcribe")
async def transcribe(audio: UploadFile = File(...), segments: bool = False) -> dict:
    data = await audio.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty audio")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="audio too large")
    # delete=False is required: the file is closed here, read by name on a worker thread, then
    # unlinked in the `finally` below. A `with` block would delete it out from under that thread.
    tmp = tempfile.NamedTemporaryFile(suffix=".audio", delete=False)  # noqa: SIM115
    try:
        tmp.write(data)
        tmp.flush()
        tmp.close()
        segs = await anyio.to_thread.run_sync(_run_transcribe, tmp.name)
        if segments:
            out = [
                {"start_ms": int(s.start * 1000), "end_ms": int(s.end * 1000), "text": s.text.strip()}
                for s in segs
            ]
            logger.info("transcribe ok bytes=%d segments=%d", len(data), len(out))  # counts only
            return {"segments": out}
        text = "".join(s.text for s in segs).strip()
        logger.info("transcribe ok bytes=%d chars=%d", len(data), len(text))  # counts only, never the text
        return {"text": text}
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp.name)  # audio discarded — never persisted
