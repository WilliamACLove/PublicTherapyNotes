# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The per-client roll-up and the one sanctioned retroactive destruction.

Bulk delete is the only path that reaches notes signed under a DIFFERENT preference than the
one in force now (parent spec §6). Counts come from presence on disk, never from a stamp.
"""
import uuid

from authhelper import make_authed_client

from app.db import SessionLocal
from app.models import Activity


def _client(c):
    return c.post("/v1/clients", json={"identifier": f"ROLL-{uuid.uuid4().hex[:6]}"}).json()["id"]


def _signed_note(c, cid, text):
    aid = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": text},
    }).json()["id"]
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = "Signed body."
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200
    return aid


def _sign_existing(c, aid, final):
    """Sign an activity that already exists (an amendment draft), giving it its own body."""
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        a.final_content = final
        s.add(a)
        s.commit()
    assert c.post(f"/v1/activities/{aid}/sign").status_code == 200


def test_rollup_counts_only_notes_that_still_hold_a_capture(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    kept_a = _signed_note(c, cid, "first capture")
    _signed_note(c, cid, "second capture")
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    _signed_note(c, cid, "third capture")

    summary = c.get(f"/v1/clients/{cid}/source-summary").json()
    assert summary["therapist_source"] == {"kept": 2, "total": 3}
    assert summary["transcript"] == {"kept": 0, "total": 3}

    c.delete(f"/v1/activities/{kept_a}/source/therapist_source")
    assert c.get(f"/v1/clients/{cid}/source-summary").json()["therapist_source"]["kept"] == 1


def test_rollup_excludes_drafts(migrated_db):
    """A draft's source is still feeding generation — it is not something she has 'kept'."""
    c = make_authed_client(migrated_db)
    cid = _client(c)
    _signed_note(c, cid, "signed capture")
    c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP", "inputs": {"text": "draft"},
    })
    assert c.get(f"/v1/clients/{cid}/source-summary").json()["therapist_source"]["total"] == 1


def test_rollup_counts_a_twice_amended_note_once(migrated_db):
    """The roll-up counts NOTES, not rows (2026-07-29 review, Minor 4). An amended note is
    several signed/amended activities, so counting rows told her "kept on 3 of 3 notes" about a
    single note she had amended twice — and the bulk-delete confirmation quoted that inflated
    number back as the blast radius."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    first = _signed_note(c, cid, "the original capture")
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]
    _sign_existing(c, second, "Amended body.")
    third = c.post(f"/v1/activities/{second}/amend").json()["id"]
    _sign_existing(c, third, "Amended twice.")

    # Non-vacuous: three rows really do exist, and each really does hold a copy (trap A).
    for aid in (first, second, third):
        assert c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["present"] is True

    summary = c.get(f"/v1/clients/{cid}/source-summary").json()
    assert summary["therapist_source"] == {"kept": 1, "total": 1}, "one note, amended twice"
    assert summary["transcript"] == {"kept": 0, "total": 1}


def test_rollup_counts_two_separate_notes_separately(migrated_db):
    """The other direction, so the fix above can't be satisfied by always answering 1."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    first = _signed_note(c, cid, "monday")
    _sign_existing(c, c.post(f"/v1/activities/{first}/amend").json()["id"], "Monday, amended.")
    _signed_note(c, cid, "tuesday")

    assert c.get(f"/v1/clients/{cid}/source-summary").json()["therapist_source"] == {
        "kept": 2, "total": 2
    }


def test_bulk_delete_clears_every_note_and_stamps_each_one(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    ids = [_signed_note(c, cid, f"capture {i}") for i in range(3)]

    assert c.get(f"/v1/clients/{cid}/source-summary").json()["therapist_source"]["kept"] == 3
    assert c.delete(f"/v1/clients/{cid}/source/therapist_source").status_code == 204

    assert c.get(f"/v1/clients/{cid}/source-summary").json()["therapist_source"]["kept"] == 0
    for aid in ids:
        side = c.get(f"/v1/activities/{aid}/source").json()["therapist_source"]
        assert side["present"] is False
        assert side["outcome"] == "deleted_on_demand"


def test_bulk_delete_only_stamps_the_notes_it_destroyed_something_on(migrated_db):
    """Reviewer R1 (2026-07-30): bulk delete passes the UNION of every chain for the client in ONE
    call, so a stamp decided per CALL ("did this purge destroy anything anywhere?") restamped every
    other note in the client as long as one note still held a capture. Three false claims, all
    reachable from the "Delete all" button:

      - a note whose capture NEVER existed (every ambient recorded session: `inputs["text"]` is "")
        went never_existed -> deleted_on_demand — "You deleted this on 30 Jul 2026" about material
        that was never there;
      - a note purged at its own sign went purged_at_sign -> deleted_on_demand with today's date —
        wrong act AND wrong date;
      - a note deleted weeks ago had its deletion date moved forward.

    Stamping is now decided per ROW, from a pre-mutation reading of that row.
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    holds = _signed_note(c, cid, "monday capture")          # the note bulk delete really destroys
    never = _signed_note(c, cid, "")                        # an ambient recorded session's shape
    earlier = _signed_note(c, cid, "wednesday capture")     # deleted by hand, before the bulk run
    assert c.delete(f"/v1/activities/{earlier}/source/therapist_source").status_code == 204

    # Non-vacuous setup: the three notes really are in three different states beforehand.
    assert c.get(f"/v1/activities/{holds}/source").json()["therapist_source"]["present"] is True
    never_before = c.get(f"/v1/activities/{never}/source").json()["therapist_source"]
    assert never_before["outcome"] == "never_existed" and never_before["at"] is None
    earlier_before = c.get(f"/v1/activities/{earlier}/source").json()["therapist_source"]
    assert earlier_before["outcome"] == "deleted_on_demand"
    assert earlier_before["at"] is not None

    assert c.delete(f"/v1/clients/{cid}/source/therapist_source").status_code == 204

    # The one note that actually held a capture records this deletion...
    holds_after = c.get(f"/v1/activities/{holds}/source").json()["therapist_source"]
    assert holds_after["outcome"] == "deleted_on_demand"
    assert holds_after["at"] is not None
    # ...and nothing else was restamped.
    assert c.get(f"/v1/activities/{never}/source").json()["therapist_source"] == never_before, (
        "a note whose capture never existed now claims she deleted it"
    )
    assert c.get(f"/v1/activities/{earlier}/source").json()["therapist_source"] == earlier_before, (
        "an earlier deletion's date was moved forward to this bulk run"
    )


def test_bulk_delete_does_not_restamp_a_note_purged_at_its_own_sign(migrated_db):
    """The third case of R1, kept separate because the wrong ACT (not just the wrong date) is what
    makes it a different false claim: `purged_at_sign` means "deleted when you signed, because it
    was not set to be kept"; `deleted_on_demand` means "you deleted this by hand, on this date"."""
    c = make_authed_client(migrated_db)
    cid = _client(c)
    assert c.put("/v1/retention", json={"retain_therapist_source": False}).status_code == 200
    purged = _signed_note(c, cid, "tuesday capture")
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    _signed_note(c, cid, "a capture that is still here")  # keeps the bulk run non-vacuous

    purged_before = c.get(f"/v1/activities/{purged}/source").json()["therapist_source"]
    assert purged_before["outcome"] == "purged_at_sign", "setup must actually purge at sign"

    assert c.delete(f"/v1/clients/{cid}/source/therapist_source").status_code == 204

    assert c.get(f"/v1/activities/{purged}/source").json()["therapist_source"] == purged_before, (
        "a note purged at its own sign was restamped as a hand deletion, dated today"
    )


def test_bulk_transcript_delete_fails_loud_if_a_recording_is_not_transcript_derived(migrated_db):
    """The per-note delete route raises on this invariant; the bulk path did not (2026-07-29
    review, Minor 7). If `transcript_derived` ever drifted false under a live recording,
    `purge_transcript_source` would silently skip its stamp while the bulk path deleted the
    recording and its segments for real — a real destruction the panel would keep reporting as
    "kept". The state is unreachable through the API today (approve sets the flag one-way), so
    it is constructed directly."""
    import pytest

    from app.models import SessionRecording

    c = make_authed_client(migrated_db)
    cid = _client(c)
    aid = _signed_note(c, cid, "capture")
    with SessionLocal() as s:
        a = s.get(Activity, uuid.UUID(aid))
        assert a.transcript_derived is False, "setup: this note was never recorded"
        s.add(SessionRecording(activity_id=a.id, mime_type="audio/webm", status="approved"))
        s.commit()

    with pytest.raises(RuntimeError, match="not transcript_derived"):
        c.delete(f"/v1/clients/{cid}/source/transcript")


def test_bulk_delete_does_not_touch_another_clients_notes(migrated_db):
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    target, bystander = _client(c), _client(c)
    _signed_note(c, target, "target capture")
    keep = _signed_note(c, bystander, "bystander capture")

    c.delete(f"/v1/clients/{target}/source/therapist_source")

    assert c.get(f"/v1/activities/{keep}/source").json()["therapist_source"]["present"] is True


def test_bulk_delete_leaves_the_signed_notes_themselves_intact(migrated_db):
    """Source material is destroyed; the clinical record never is."""
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    aid = _signed_note(c, cid, "capture")
    c.delete(f"/v1/clients/{cid}/source/therapist_source")
    note = c.get(f"/v1/activities/{aid}").json()
    assert note["status"] == "signed"
    assert note["final_content"] == "Signed body."


def test_rollup_and_bulk_delete_are_owner_scoped(migrated_db):
    a_client = make_authed_client(migrated_db)
    b_client = make_authed_client(migrated_db)
    cid = _client(a_client)
    aid = _signed_note(a_client, cid, "mine")
    assert b_client.get(f"/v1/clients/{cid}/source-summary").status_code == 404
    assert b_client.delete(f"/v1/clients/{cid}/source/therapist_source").status_code == 404
    assert a_client.get(f"/v1/activities/{aid}/source").json()["therapist_source"]["present"] is True


def test_bulk_delete_reaches_an_open_draft_amendment_of_a_completed_note(migrated_db):
    """Review Finding 1 (2026-07-28, this task): the per-client scan is filtered to
    signed/amended activities, but `amend()` copies the capture onto a fresh DRAFT child
    (`activities.py`) and that draft is excluded by the status filter on its own. Bulk delete
    must still reach it via the chain — exactly as the per-note delete does through
    `chain_activity_ids`, which carries no status filter — or "delete all" leaves a live
    verbatim copy on a note the therapist never touched, served back in full by the "what the
    AI saw" audit trail.
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    first = _signed_note(c, cid, "the original capture")
    second = c.post(f"/v1/activities/{first}/amend").json()["id"]  # still a draft

    with SessionLocal() as s:
        row = s.get(Activity, uuid.UUID(second))
        row.model_audit = [{
            "label": "synthesis", "egress": False, "provider": "local", "tier": 1,
            "sent": "SYSTEM...\n\nORIGINAL SESSION CONTENT:\nthe original capture",
            "response": "a generated draft", "raw_response": None, "substitutions": [],
            "entities_redacted": 0,
        }]
        s.add(row)
        s.commit()

    # Prove the copy is really there before claiming it is gone.
    before_source = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert before_source["present"] is True, "setup must actually leave a copy on the draft"
    before_audit = c.get(f"/v1/activities/{second}/audit").json()
    assert before_audit["status"] == "available", "setup must actually produce an audit trail"
    assert "the original capture" in before_audit["calls"][0]["sent"], (
        "setup must actually embed the capture verbatim, or this proves nothing"
    )

    assert c.delete(f"/v1/clients/{cid}/source/therapist_source").status_code == 204

    after_source = c.get(f"/v1/activities/{second}/source").json()["therapist_source"]
    assert after_source["present"] is False, (
        "bulk delete left a live copy of the capture on an open draft amendment"
    )
    after_audit = c.get(f"/v1/activities/{second}/audit").json()
    # Fix wave, Important 1 (2026-08-02): `second` is itself a draft, never signed, so
    # "cleared" (rendered as "...cleared when this note was signed") would name an event that
    # never happened to this row — `get_audit` now reports "unavailable" for any draft with no
    # stored audit. The load-bearing fact here is unchanged: `calls` is empty.
    assert after_audit == {"status": "unavailable", "calls": []}, (
        "the open draft amendment's audit trail still serves the capture "
        "she was told was deleted"
    )


def test_bulk_delete_does_not_touch_a_standalone_draft(migrated_db):
    """The union-of-chains fix must not regress into 'delete every activity for the client'.
    A draft that is NOT part of any completed note's chain is still feeding generation,
    verification and the safety scan, and bulk delete must leave it alone. (Until 2026-08-02 this
    docstring added "the per-note delete refuses it outright with a 409" — no longer true: the
    per-note delete now ALLOWS a draft's therapist source, deliberately, with a receipt. The bulk
    path is unchanged and still reaches only material behind a completed note.)
    """
    c = make_authed_client(migrated_db)
    assert c.put("/v1/retention", json={"retain_therapist_source": True}).status_code == 200
    cid = _client(c)
    _signed_note(c, cid, "a signed note's capture")
    draft_id = c.post("/v1/activities", json={
        "client_id": cid, "type": "session_note", "format": "PIRP",
        "inputs": {"text": "a standalone in-progress capture"},
    }).json()["id"]

    assert c.delete(f"/v1/clients/{cid}/source/therapist_source").status_code == 204

    side = c.get(f"/v1/activities/{draft_id}/source").json()["therapist_source"]
    assert side["present"] is True, "bulk delete reached a draft outside any completed chain"
