# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Opt-in REAL round-trip through Ollama Cloud. SKIPPED unless OLLAMA_CLOUD_API_KEY is
EXPORTED as a shell environment variable (never runs in CI). A key present only in .env is
loaded into settings for real runs but does NOT trigger this test -- the skip-gate reads
os.environ directly. Proves the WIRE end-to-end (auth, streaming, NDJSON parse, rehydration);
the leak gate already proves the firewall. Run on hardware."""

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.sink import loopback_sink

pytestmark = pytest.mark.skipif(
    not os.environ.get("OLLAMA_CLOUD_API_KEY"),
    reason=(
        "export OLLAMA_CLOUD_API_KEY as a shell environment variable to run the real "
        "Ollama Cloud round-trip (a .env-only key is not enough -- this gate reads os.environ)"
    ),
)

client = TestClient(app)


def test_real_ollama_cloud_round_trip():
    loopback_sink.reset()
    r = client.post("/v1/infer", json={
        "prompt": "Write the single word: hello. Client Jordan Vance was present.",
        "provider": "ollama_cloud", "minimum_inference_tier": 3,
        "activity_type": "session_note", "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 200, r.text
    assert r.headers["X-TN-Egress"] == "true"
    assert r.headers["X-TN-Provider"] == "ollama_cloud"
    assert r.headers["X-TN-Tier"] == "3"
    # A real completion came back and rehydration ran without error.
    assert len(r.text) > 0


# NOTE: the module-level `pytestmark` above ANDs with this per-function skip (pytest stacks
# skip marks): this test runs only when BOTH OLLAMA_CLOUD_API_KEY and ANTHROPIC_API_KEY are
# exported. That's acceptable for this slice -- the real Anthropic run happens in the §8.4
# live-validation phase with both keys exported anyway. See task-5-brief.md Step 3 note.
@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason=(
        "export ANTHROPIC_API_KEY as a shell environment variable to run the real "
        "Anthropic round-trip (a .env-only key is not enough -- this gate reads os.environ)"
    ),
)
def test_real_anthropic_round_trip():
    loopback_sink.reset()
    r = client.post("/v1/infer", json={
        "prompt": "Write the single word: hello. Client Jordan Vance was present.",
        "provider": "local", "model": "claude-opus-4-8", "minimum_inference_tier": 4,
        "activity_type": "session_note", "known_entities": ["Jordan Vance"],
    })
    assert r.status_code == 200, r.text
    assert r.headers["X-TN-Egress"] == "true"
    assert r.headers["X-TN-Provider"] == "anthropic"
    assert r.headers["X-TN-Tier"] == "4"
    assert len(r.text) > 0
