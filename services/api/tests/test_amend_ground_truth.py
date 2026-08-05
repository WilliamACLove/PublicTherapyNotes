# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Retention slice 3: can an amendment be checked against what the note was written from?

The rule is deliberately NOT the same as `scan_status == "not_run"` (the safety axis, slice 1):
that keys on `inputs["text"]` being empty, while this also fires for a transcript-derived note
whose therapist ALSO typed something — there the lexicon floor runs, but the client's verbatim
words are still absent from the verification corpus. Two different facts, two different signals.
"""
import pytest

from app.models import Activity
from app.retention import amend_checkable


def _activity(text: str | None, transcript_derived: bool) -> Activity:
    return Activity(inputs={"text": text} if text is not None else {},
                    transcript_derived=transcript_derived)


@pytest.mark.parametrize("text,derived,expected", [
    ("what I typed", False, True),    # typed, capture kept  -> checkable
    (None, False, False),             # typed, capture deleted / never kept
    ("   ", False, False),            # whitespace-only is not a capture (has_therapist_text)
    (None, True, False),              # recorded, transcript deleted
    ("", True, False),                # recorded, transcript kept — amend can't read it
    ("what I typed", True, False),    # recorded AND typed — the client's words are still absent
])
def test_amend_checkable_truth_table(text, derived, expected):
    assert amend_checkable(_activity(text, derived)) is expected


def test_get_one_reports_checkable_for_a_kept_capture(client):
    cid = client.post("/v1/clients", json={"identifier": "GT-1", "name": "T"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "what I typed"},
    }).json()["id"]
    assert client.get(f"/v1/activities/{aid}").json()["amend_checkable"] is True


def test_get_one_reports_not_checkable_when_the_capture_is_absent(client):
    cid = client.post("/v1/clients", json={"identifier": "GT-2", "name": "T"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {},
    }).json()["id"]
    assert client.get(f"/v1/activities/{aid}").json()["amend_checkable"] is False


def _signed_note(client, ident: str, text: str) -> tuple[str, str]:
    cid = client.post("/v1/clients", json={"identifier": ident, "name": "T"}).json()["id"]
    aid = client.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    put_resp = client.put(f"/v1/activities/{aid}", json={"final_content": "Problem\nClient reported low mood."})
    assert put_resp.status_code == 200, put_resp.text
    sign_resp = client.post(f"/v1/activities/{aid}/sign")
    assert sign_resp.status_code == 200, sign_resp.text
    return cid, aid


def test_amend_stamps_false_when_the_capture_is_gone(client):
    _cid, aid = _signed_note(client, "GT-3", "what I typed")
    del_resp = client.delete(f"/v1/activities/{aid}/source/therapist_source")
    assert del_resp.status_code == 204, del_resp.text
    new_id = client.post(f"/v1/activities/{aid}/amend").json()["id"]
    prov = client.get(f"/v1/activities/{new_id}").json()["provenance"]
    assert prov["amend"] == {"checked_against_original": False}


def test_the_stamp_is_frozen_at_amend_time_not_recomputed_on_read(client):
    """A later deletion must NOT retroactively falsify a signed clinical record.

    Amend while the capture is present (stamp True), THEN delete the capture. The stamp must
    still read True: at the moment of amending, the check really was performed. Recomputing at
    read time would flip it to False and make the record claim something untrue about its own
    past. This test fails if the stamp is ever replaced by a derived value.
    """
    _cid, aid = _signed_note(client, "GT-4", "what I typed")
    new_id = client.post(f"/v1/activities/{aid}/amend").json()["id"]
    assert client.get(f"/v1/activities/{new_id}").json()["provenance"]["amend"] == {
        "checked_against_original": True
    }

    # The capture is chain-scoped, so deleting it reaches both rows either way. `new_id` is
    # still a "draft" (amend() only flips `src`/`aid` to "amended"), and delete_source()
    # rejects deletes against a draft ("a draft's source is still in use — delete the draft
    # instead") — so this deletes from the signed-turned-amended parent, `aid`, instead.
    del_resp = client.delete(f"/v1/activities/{aid}/source/therapist_source")
    assert del_resp.status_code == 204, del_resp.text  # a 409/404 here would make the test vacuous

    assert client.get(f"/v1/activities/{new_id}").json()["provenance"]["amend"] == {
        "checked_against_original": True
    }, "the stamp was recomputed on read — a later deletion must not rewrite a past fact"
