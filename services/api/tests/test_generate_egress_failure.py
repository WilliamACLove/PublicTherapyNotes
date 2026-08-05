# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""A generation that dies AFTER the de-identified note has already left (2026-08-01).

Before this, `generate()` returned from the failure path having written nothing at all — so a
note whose de-identified content had genuinely reached the provider she chose carried no
`provider`/`egress` keys, and the trust receipt resolved that absence to the POSITIVE claim
"No model ran on this version." Understating egress is the one direction this product must
never err in: the whole pitch is "you don't have to trust us, there are receipts."

The write is driven by the gateway's own headers, which it emits before it ever calls an
outside adapter, so these tests pin both directions — that an egress that happened is
recorded, and that the absence of that signal is never inflated into one."""
import uuid

import httpx
import respx
from authhelper import make_authed_client
from conftest import _env
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Activity, AuditEvent

CLOUD = {
    "X-TN-Tier": "4", "X-TN-Provider": "anthropic", "X-TN-Egress": "true",
    "X-TN-Anonymization": "applied", "X-TN-Entities-Redacted": "3",
}
LOCAL = {
    "X-TN-Tier": "1", "X-TN-Provider": "local", "X-TN-Egress": "false",
    "X-TN-Anonymization": "not_applicable_local",
}


def _draft(c, text="the original capture"):
    cid = c.post("/v1/clients", json={"identifier": f"EF-{uuid.uuid4().hex[:6]}"}).json()["id"]
    return c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]


def _generate(c, aid, side_effect):
    """Drive generate() to completion against a gateway that fails part-way through."""
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=side_effect)
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200, r.text
        r.read()  # drive the stream AND the post-stream block that records the attempt


def _provenance(aid):
    with SessionLocal() as s:
        return s.get(Activity, uuid.UUID(aid)).provenance or {}


def test_a_generation_that_dies_after_egress_records_what_left(migrated_db):
    """The headline case: Pass 1 sent the note to the cloud, then the run broke. The note must
    carry what left, or the receipt claims no model ran."""
    c = make_authed_client(migrated_db)
    aid = _draft(c)
    assert _provenance(aid).get("last_attempt") is None, "setup: nothing recorded before the run"

    _generate(c, aid, [_env("m", headers=CLOUD), _env("e", headers=CLOUD),
                       httpx.ConnectError("the stream broke after the note had left")])

    attempt = _provenance(aid)["last_attempt"]
    assert attempt["outcome"] == "no_response"
    assert attempt["egress"] is True
    assert attempt["provider"] == "anthropic"   # the receipt names it; never hardcoded web-side
    assert attempt["tier"] == 4
    assert attempt["entities_redacted"] == 3    # "…with 3 identifiers removed first"


def test_the_failed_attempt_carries_no_note_text(migrated_db):
    """It sits on a row whose content can be purged at any moment, so it holds provenance only.
    A prompt or a draft fragment smuggled in here would survive a purge that promised otherwise."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, text="Rebecca said she felt like a burden to her sister")

    _generate(c, aid, [_env("m", headers=CLOUD),
                       httpx.ConnectError("died during Pass 1")])

    attempt = _provenance(aid)["last_attempt"]
    assert set(attempt) == {"outcome", "egress", "provider", "tier", "entities_redacted"}
    assert "Rebecca" not in str(attempt)
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft is None, "a failed run drafts nothing"


def test_a_refused_egress_records_no_attempt(migrated_db):
    """The firewall refused, so nothing left. "No model ran on this version." is TRUE here and
    must stay — inflating a refusal into an egress claim would frighten a therapist over an
    event where the protection worked exactly as promised."""
    c = make_authed_client(migrated_db)
    aid = _draft(c)

    _generate(c, aid, [httpx.Response(
        409,
        headers={"X-TN-Refusal-Reason": "residual_after_scrub", "X-TN-Egress": "false"},
        json={"detail": "egress refused", "reason": "residual_after_scrub"},
    )])

    assert _provenance(aid).get("last_attempt") is None


def test_a_local_run_that_fails_records_no_attempt(migrated_db):
    """Nothing left the equipment she controls, so there is nothing to disclose. This is also
    the answer to "does this ever fire on a local model?" — it does not."""
    c = make_authed_client(migrated_db)
    aid = _draft(c)

    _generate(c, aid, [_env("m", headers=LOCAL), _env("e", headers=LOCAL),
                       httpx.ConnectError("local model service fell over")])

    assert _provenance(aid).get("last_attempt") is None


def test_an_unreachable_gateway_records_no_attempt(migrated_db):
    """No headers at all means the gateway never answered — and the gateway is the sole egress
    point, so nothing left. Read as the absence of a claim, never as one."""
    c = make_authed_client(migrated_db)
    aid = _draft(c)

    _generate(c, aid, httpx.ConnectError("gateway unreachable"))

    assert _provenance(aid).get("last_attempt") is None


def test_a_failed_attempt_does_not_overwrite_the_last_successful_run(migrated_db):
    """`ai_draft` still holds what the successful run produced. Re-attributing that visible text
    to a run that produced none of it is a different false claim, not a fix — so the attempt is
    recorded ALONGSIDE the generation keys, and both survive."""
    c = make_authed_client(migrated_db)
    aid = _draft(c)

    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            side_effect=lambda request: _env("A locally drafted note.", headers=LOCAL)
        )
        c.post(f"/v1/activities/{aid}/generate").read()

    before = _provenance(aid)
    assert before["egress"] is False and before["provider"] == "local", "setup: a local success"
    assert before.get("model"), "setup: the successful run stamped its model"

    _generate(c, aid, [_env("m", headers=CLOUD),
                       httpx.ConnectError("the cloud regeneration broke after the note left")])

    after = _provenance(aid)
    assert after["egress"] is False, "the drafted text is still the local one — do not re-attribute it"
    assert after["provider"] == "local"
    assert after["model"] == before["model"]
    assert after["last_attempt"]["provider"] == "anthropic"  # …and the egress is still disclosed
    with SessionLocal() as s:
        assert s.get(Activity, uuid.UUID(aid)).ai_draft == "A locally drafted note."


def test_the_failed_attempt_is_audited(migrated_db):
    """An egress that failed is exactly as worth counting as one that worked."""
    c = make_authed_client(migrated_db)
    aid = _draft(c)

    _generate(c, aid, [_env("m", headers=CLOUD),
                       httpx.ConnectError("died during Pass 1")])

    with SessionLocal() as s:
        events = s.scalars(select(AuditEvent).where(AuditEvent.target == aid)).all()
    failed = [e for e in events if e.action == "inference_failed"]
    assert len(failed) == 1
    assert failed[0].egress is True
    assert failed[0].provider == "anthropic"
