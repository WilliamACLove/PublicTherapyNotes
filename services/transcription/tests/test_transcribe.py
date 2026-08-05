# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2a: local STT endpoint. The faster-whisper model is mocked (loading a real model + a real
audio fixture is a deploy/Part-C concern, not a unit test); these assert the endpoint contract:
multipart in -> {text} out, empty -> 400, and that the uploaded audio is NOT persisted."""
import io
import os

from fastapi.testclient import TestClient

from app import main


class _FakeSeg:
    def __init__(self, text, start=0.0, end=1.0):
        self.text = text
        self.start = start
        self.end = end


def test_transcribe_returns_joined_text(monkeypatch):
    class _FakeModel:
        def transcribe(self, path, **kw):
            return ([_FakeSeg(" hello"), _FakeSeg(" world")], {"language": "en"})

    monkeypatch.setattr(main, "_get_model", lambda: _FakeModel())
    c = TestClient(main.app)
    r = c.post("/v1/transcribe", files={"audio": ("d.webm", io.BytesIO(b"RIFFfake"), "audio/webm")})
    assert r.status_code == 200
    assert r.json()["text"] == "hello world"


def test_transcribe_empty_audio_400(monkeypatch):
    monkeypatch.setattr(main, "_get_model", lambda: (_ for _ in ()).throw(AssertionError("model must not be called")))
    c = TestClient(main.app)
    r = c.post("/v1/transcribe", files={"audio": ("d.webm", io.BytesIO(b""), "audio/webm")})
    assert r.status_code == 400


def test_transcribe_discards_uploaded_audio(monkeypatch):
    """Proves the `finally: os.unlink(...)` in main.transcribe actually runs and the temp
    audio file is gone afterward — the non-persistence guarantee, not just an assertion."""
    seen_paths: list[str] = []

    class _FakeModel:
        def transcribe(self, path, **kw):
            # The temp file must exist while transcription is in progress...
            assert os.path.exists(path)
            seen_paths.append(path)
            return ([_FakeSeg(" hi")], {"language": "en"})

    monkeypatch.setattr(main, "_get_model", lambda: _FakeModel())

    unlinked_paths: list[str] = []
    real_unlink = os.unlink

    def spy_unlink(path, *a, **kw):
        unlinked_paths.append(path)
        return real_unlink(path, *a, **kw)

    monkeypatch.setattr(main.os, "unlink", spy_unlink)

    c = TestClient(main.app)
    r = c.post("/v1/transcribe", files={"audio": ("d.webm", io.BytesIO(b"RIFFfake"), "audio/webm")})

    assert r.status_code == 200
    assert seen_paths, "model.transcribe was never called"
    # ...and it must have been unlinked (discarded), and be gone from disk, right after.
    assert unlinked_paths == seen_paths
    assert not os.path.exists(seen_paths[0])


def test_transcribe_segments_mode_returns_timestamped_segments(monkeypatch):
    class _FakeModel:
        def transcribe(self, path, **kw):
            return (
                iter([_FakeSeg(" hello", 0.0, 1.5), _FakeSeg(" world", 1.5, 3.25)]),
                {"language": "en"},
            )

    monkeypatch.setattr(main, "_get_model", lambda: _FakeModel())
    c = TestClient(main.app)
    r = c.post(
        "/v1/transcribe?segments=true",
        files={"audio": ("s.webm", io.BytesIO(b"RIFFfake"), "audio/webm")},
    )
    assert r.status_code == 200
    assert r.json() == {
        "segments": [
            {"start_ms": 0, "end_ms": 1500, "text": "hello"},
            {"start_ms": 1500, "end_ms": 3250, "text": "world"},
        ]
    }


def test_transcribe_text_mode_unchanged(monkeypatch):
    """The M2a dictation contract is byte-identical without the segments flag."""

    class _FakeModel:
        def transcribe(self, path, **kw):
            return (iter([_FakeSeg(" hello"), _FakeSeg(" world")]), {"language": "en"})

    monkeypatch.setattr(main, "_get_model", lambda: _FakeModel())
    c = TestClient(main.app)
    r = c.post("/v1/transcribe", files={"audio": ("d.webm", io.BytesIO(b"RIFFfake"), "audio/webm")})
    assert r.status_code == 200
    assert r.json() == {"text": "hello world"}


def test_transcribe_oversize_413(monkeypatch):
    monkeypatch.setattr(main, "MAX_AUDIO_BYTES", 8)
    monkeypatch.setattr(
        main, "_get_model", lambda: (_ for _ in ()).throw(AssertionError("model must not be called"))
    )
    c = TestClient(main.app)
    r = c.post(
        "/v1/transcribe", files={"audio": ("d.webm", io.BytesIO(b"123456789"), "audio/webm")}
    )
    assert r.status_code == 413
