# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""`PUT /v1/activities/{id}` must not destroy a draft's capture without a record.

The hole: `update()` overwrote `inputs` wholesale, so a body that omitted `text` — or set it to
"" — destroyed the therapist's capture and wrote no `provenance["retention"]` stamp at all. A
destruction with no record, in the one feature whose entire premise is that every destruction
leaves one. Every other destruction path (sign, per-note delete, bulk delete, discard) stamps.

Why REFUSING is the fix rather than stamping. Two alternatives were considered and rejected:

  - Stamping alone would be a FALSE receipt. `model_audit` embeds the capture verbatim in the
    stored generation prompt and `ai_draft` is derived from it, so a `therapist_source: deleted`
    stamp would claim a destruction while the same text sat in two other columns.
  - Calling `purge_therapist_source` would over-destroy. On a draft (no `final_content`),
    `purge_mindmap_quotes_not_in_final_content` purges ALL of that activity's mindmap
    groundings — curated work she never asked to lose, triggered by clearing a text box.

The product had already answered this question elsewhere: `delete_source` refuses on a draft
with "a draft's source is still in use — delete the draft instead". There is deliberately no
"destroy my capture but keep the draft" operation, and PUT was quietly providing one. So the
invariant now holds for every writer rather than for every writer we happened to call: the only
writers that destroy a capture are the ones that record it."""
import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import Activity


def _draft(c, text: str):
    cid = c.post("/v1/clients", json={"identifier": f"UPD-{uuid.uuid4().hex[:6]}"}).json()["id"]
    return c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": text, "session_date": "2026-08-01"},
    }).json()["id"]


def _row(aid: str) -> Activity:
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        s.expunge(a)
        return a


def test_clearing_a_capture_is_refused_and_nothing_changes(migrated_db):
    c = make_authed_client(migrated_db)
    aid = _draft(c, "she described the argument with her sister in detail")

    r = c.put(f"/v1/activities/{aid}", json={"inputs": {"text": "", "session_date": "2026-08-01"}})
    assert r.status_code == 409
    # The therapist reads this verbatim — CaptureForm surfaces an ApiError's detail.
    assert "stay with this draft until you sign" in r.json()["detail"]

    a = _row(aid)
    assert a.inputs["text"] == "she described the argument with her sister in detail"
    # The point of the whole item: no destruction, and therefore no stamp claiming one either.
    assert (a.provenance or {}).get("retention") is None


def test_omitting_text_entirely_is_refused(migrated_db):
    """The subtler shape of the same write. `inputs` is replaced wholesale, so a body that
    simply does not mention `text` destroys it just as surely as one that blanks it — and a
    scripted client updating only `session_date` would have done exactly that."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, "the capture")

    r = c.put(f"/v1/activities/{aid}", json={"inputs": {"session_date": "2026-08-02"}})
    assert r.status_code == 409
    assert _row(aid).inputs["text"] == "the capture"


def test_whitespace_is_not_a_capture(migrated_db):
    """`has_therapist_text` treats '   ' as absent everywhere else in the product; overwriting
    real text with it is a destruction wearing a disguise."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, "the capture")

    assert c.put(f"/v1/activities/{aid}", json={"inputs": {"text": "   "}}).status_code == 409
    assert _row(aid).inputs["text"] == "the capture"


def test_an_ordinary_edit_still_works(migrated_db):
    """Replacing a capture with a different capture destroys nothing — the material is still
    there. Refusing this would be the fix overreaching into ordinary editing."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, "first pass at the capture")

    r = c.put(f"/v1/activities/{aid}", json={"inputs": {"text": "a fuller second pass"}})
    assert r.status_code == 200
    assert _row(aid).inputs["text"] == "a fuller second pass"


def test_writing_an_empty_capture_over_an_empty_one_is_allowed(migrated_db):
    """The live UI path. A recorded session creates its activity at record-start with no typed
    text, and `CaptureForm` PUTs the capture box — often still empty — immediately before
    generating. Nothing is destroyed, so nothing is refused; breaking this would break every
    recorded session for a rule about deletions."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, "")

    r = c.put(f"/v1/activities/{aid}", json={
        "inputs": {"text": "", "session_date": "2026-08-01", "location": "office"}
    })
    assert r.status_code == 200
    assert _row(aid).inputs["location"] == "office"


def test_the_refusal_does_not_block_final_content(migrated_db):
    """Autosave of the note body shares this endpoint and must be untouched."""
    c = make_authed_client(migrated_db)
    aid = _draft(c, "the capture")

    r = c.put(f"/v1/activities/{aid}", json={"final_content": "the edited note body"})
    assert r.status_code == 200
    a = _row(aid)
    assert a.final_content == "the edited note body"
    assert a.inputs["text"] == "the capture"
