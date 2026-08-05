# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""generate() must not destroy `activity.provenance`'s pre-existing keys (Task 4b, added
mid-slice 2026-07-27).

The post-stream persist block replaced `activity.provenance` wholesale, with no
`**(a.provenance or {})` spread — so regenerating a draft dropped whatever `amend` or a
retention purge had already written there. `amend` writes `amends_id`
(`app/activities.py:505-508`); `chain_activity_ids` (`app/retention.py:145`) walks that link to
build the amendment chain that every chain-scoped therapist-source purge relies on. Sign ->
amend -> regenerate the amendment is an entirely ordinary workflow (regenerating is the main
reason to amend), and it silently orphaned the regenerated amendment from its own chain: the
chain-scoped purge then never reached it, and its copy of the capture survived a delete the
therapist was told was complete.

Each test asserts the key exists BEFORE generate runs, so a failure that's really a setup bug
(the key was never there in the first place) cannot be mistaken for the regression."""
import uuid

import respx
from authhelper import make_authed_client
from conftest import _env

from app.config import settings
from app.db import SessionLocal
from app.models import Activity
from app.retention import chain_activity_ids, retention_stamp


def _draft(c, text="the original capture"):
    cid = c.post("/v1/clients", json={"identifier": f"GP-{uuid.uuid4().hex[:6]}"}).json()["id"]
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    return cid, aid


def _sign(c, aid, final="Signed body."):
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = final
        s.add(a)
        s.commit()
    r = c.post(f"/v1/activities/{aid}/sign")
    assert r.status_code == 200, r.text


def _regenerate(c, aid):
    """Drive a full generate() call to completion against a mocked gateway that answers every
    request (Pass-1 x2, Pass-2 synthesis, and any judge/safety calls) with the same short note
    body — matches tests/test_generate_persist_guard.py's `side_effect=` shape, which exists
    for exactly this "don't care how many calls land, just answer them all" case."""
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            side_effect=lambda request: _env("Regenerated note body.")
        )
        r = c.post(f"/v1/activities/{aid}/generate")
        assert r.status_code == 200, r.text
        r.read()  # drive the stream + the post-stream persist block


def test_amends_id_survives_a_regeneration(migrated_db):
    """The narrowest reproduction: regenerating an amendment must not drop the link that
    makes it an amendment at all."""
    c = make_authed_client(migrated_db)
    _, first = _draft(c)
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]

    with SessionLocal() as s:
        before = s.get(Activity, uuid.UUID(second)).provenance
    assert before["amends_id"] == first, "setup must actually link the amendment before generate runs"

    _regenerate(c, second)

    with SessionLocal() as s:
        after = s.get(Activity, uuid.UUID(second)).provenance
    assert after["amends_id"] == first, "generate() dropped amends_id — the amendment is orphaned"


def test_chain_stays_intact_and_delete_still_reaches_a_regenerated_amendment(migrated_db):
    """The harm: without the fix, the chain-scoped therapist-source delete never reaches a
    regenerated amendment, and its copy of the capture survives a delete the therapist was
    told was complete (spec §5, trap A)."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, first = _draft(c, text="the original capture")
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]

    assert c.get(f"/v1/activities/{second}/source").json()["therapist_source"]["present"] is True, (
        "setup must actually leave a copy on the regenerated amendment before the delete, "
        "or its later absence proves nothing"
    )

    _regenerate(c, second)

    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(first))
        ids = chain_activity_ids(s, a)
    assert set(ids) == {uuid.UUID(first), uuid.UUID(second)}, (
        "the regenerated amendment fell out of its own chain"
    )

    assert c.delete(f"/v1/activities/{first}/source/therapist_source").status_code == 204

    side = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert side["present"] is False, (
        "the regenerated amendment kept its copy of the capture — the delete was a lie"
    )


def test_retention_stamp_survives_a_regeneration(migrated_db):
    """A chain-wide delete stamps `deleted_on_demand` on an in-chain draft amendment too
    (purge_therapist_source is chain-scoped). Regenerating that draft must not erase the
    record of the deletion or restamp it with a new date."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _, first = _draft(c, text="the original capture")
    _sign(c, first)
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]  # still a draft

    assert c.delete(f"/v1/activities/{first}/source/therapist_source").status_code == 204

    with SessionLocal() as s:
        stamp = retention_stamp(s.get(Activity, uuid.UUID(second)), "therapist_source")
    assert stamp is not None and stamp["outcome"] == "deleted_on_demand", (
        "setup must actually stamp the open sibling before generate runs"
    )
    original_at = stamp["at"]
    assert original_at is not None

    # 2026-08-01 (Task 4): the chain-wide purge above also emptied `second.inputs["text"]` —
    # this test is about the retention stamp surviving a regenerate, not about the empty-source
    # guard (see test_generate_empty_source.py for that), so restore real source text before
    # regenerating rather than let an unrelated guard block it.
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(second))
        a.inputs = {"text": "a fresh capture, typed after the deletion"}
        s.add(a)
        s.commit()

    _regenerate(c, second)

    with SessionLocal() as s:
        after = retention_stamp(s.get(Activity, uuid.UUID(second)), "therapist_source")
    assert after is not None and after["outcome"] == "deleted_on_demand", (
        "generate() erased the retention stamp"
    )
    assert after["at"] == original_at, "generate() restamped the deletion with a new date"
