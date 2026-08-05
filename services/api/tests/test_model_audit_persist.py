# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""Generate -> persist integration test for the model_audit trail (C4).

Drives a real `POST /activities/{id}/generate` through the full pipeline — the two
Pass-1 analyses, the streamed synthesis, the verification judge, and the safety scan —
with the gateway mocked via respx (NDJSON envelopes, see conftest._env). Then re-reads
`activity.model_audit` straight from the DB (not the API response) and asserts every
labelled call actually landed. Mutation-proof: checks the exact label set, not merely
that the list is non-empty — a stray missing `audit=` thread on any one pipeline call
site would shrink this set and fail the test.
"""

import uuid

import respx
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity


def test_all_audit_labels_persist(client, auth_headers):
    cid = client.post(
        "/v1/clients", json={"identifier": "AUDIT-PERSIST"}, headers=auth_headers
    ).json()["id"]
    a = client.post(
        "/v1/activities",
        json={
            "client_id": cid, "type": "session_note", "format": "PIRP",
            "inputs": {
                "text": "I have not slept in three days.",
                "session_date": "2026-07-01", "location": "In-Person",
            },
        },
        headers=auth_headers,
    ).json()

    # A note that paraphrases the session input into third person: exact + tolerant
    # matching both fail, so verify_spans falls through to the grounding judge (on by
    # default) — the same fixture shape as test_amend_recomputes_provenance_and_verification.
    note = (
        "**Problem**\nClient reported that they have not slept in three days.\n"
        "**Intervention**\nx\n**Response**\nx\n**Plan**\nx"
    )
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
            _env("m"),                                # analysis:modalities
            _env("e"),                                # analysis:engagement
            _env(note),                               # synthesis (streamed)
            _env("VERDICT: yes\nCONFIDENCE: high"),   # verification-judge
            _env("NONE"),                              # safety-scan
        ])
        with client.stream(
            "POST", f"/v1/activities/{a['id']}/generate", headers=auth_headers
        ) as r:
            "".join(r.iter_text())

    with SessionLocal() as s:
        row = s.get(Activity, uuid.UUID(a["id"]))
        assert row.model_audit is not None
        labels = [c["label"] for c in row.model_audit]

    # exact set (not subset) — a dropped `audit=` thread on any call site shrinks this.
    assert set(labels) == {
        "analysis:modalities", "analysis:engagement", "synthesis",
        "verification-judge", "safety-scan",
    }
    # each label appears exactly once for this single-span, single-judge-call fixture
    assert len(labels) == 5
