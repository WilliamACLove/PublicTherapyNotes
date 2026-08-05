# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid

from app.models import SafetyDetection
from app.safety_view import assemble_safety


def _row(acknowledged=False, in_note=True, cat="suicidal_ideation"):
    return SafetyDetection(id=uuid.uuid4(), activity_id=uuid.uuid4(), category=cat,
                           span_text="I want to die", detected_by="lexicon",
                           in_note=in_note, acknowledged=acknowledged)


def test_none_detected_complete():
    v = assemble_safety([], "complete")
    assert v["receipt_state"] == "none" and v["counts"]["total"] == 0
    assert v["scan_incomplete"] is False


def test_incomplete_scan_overrides_none():
    v = assemble_safety([], "model_unavailable")
    assert v["receipt_state"] == "incomplete"
    assert v["scan_incomplete"] is True


def test_needs_review_when_unacknowledged():
    v = assemble_safety([_row(acknowledged=False)], "complete")
    assert v["receipt_state"] == "needs-review"


def test_reviewed_when_all_acknowledged():
    v = assemble_safety([_row(acknowledged=True), _row(acknowledged=True)], "complete")
    assert v["receipt_state"] == "reviewed"
    assert v["counts"] == {"total": 2, "acknowledged": 2, "not_in_note": 0}
    assert v["scan_incomplete"] is False


def test_incomplete_scan_with_lexicon_detections_not_masked():
    # The dead-end this guards against: the model pass failed BUT the deterministic
    # lexicon floor still found a row. `receipt_state` resolves off the rows (not
    # zero), so it would read as "needs-review"/"reviewed" — `scan_incomplete` must
    # stay `True` regardless so the review-acknowledge gate/affordance isn't masked.
    v = assemble_safety([_row(acknowledged=True)], "model_unavailable", review_acknowledged=False)
    assert v["receipt_state"] == "incomplete"
    assert v["scan_incomplete"] is True


def test_incomplete_scan_unacked_row_is_needs_review_first():
    v = assemble_safety([_row(acknowledged=False)], "model_unavailable")
    assert v["receipt_state"] == "needs-review"
    assert v["scan_incomplete"] is True


def test_incomplete_scan_clears_once_review_acknowledged():
    v = assemble_safety([_row(acknowledged=True)], "model_unavailable", review_acknowledged=True)
    assert v["receipt_state"] == "reviewed"
    assert v["scan_incomplete"] is False


def test_not_run_is_its_own_state_not_none():
    # Retention slice 1 fix-round: "not_run" (app/activities.py::amend, no source text to
    # scan) must never fold into "none" — that would render a scan that never ran as one
    # that came back clean, exactly this module's own docstring warning.
    v = assemble_safety([], "not_run")
    assert v["receipt_state"] == "not-checked"


def test_not_run_does_not_set_scan_incomplete():
    # `scan_incomplete` stays keyed on "model_unavailable" only. Setting it for "not_run"
    # too would make the client Sign gate (which mirrors this flag, NoteView.svelte) block
    # signing an amendment with no source — but D6/sign()'s own 409 (activities.py:416)
    # never blocks on "not_run", so the client must not either.
    v = assemble_safety([], "not_run", review_acknowledged=False)
    assert v["scan_incomplete"] is False


def test_not_run_with_unacknowledged_row_is_needs_review_first():
    # Defensive on the pure function: `amend` never writes SafetyDetection rows alongside
    # "not_run" in practice (the lexicon loop is skipped entirely when there's no source),
    # but `needs-review` must still take priority if a row were ever present regardless.
    v = assemble_safety([_row(acknowledged=False)], "not_run")
    assert v["receipt_state"] == "needs-review"
