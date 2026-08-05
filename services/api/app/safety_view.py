# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Assemble the safety banner list + receipt-line state from safety_detection rows.

Rows are the single source of truth; the banner, receipt line, and sign gate all derive
from them. Honest states (ADR-0005 discipline): 'none' never implies the source was safe
(it says *detected*), and an incomplete scan is its own state, never a reassuring 'none'.

Retention slice 1 fix-round: `scan_status == "not_run"` (amend with no source text —
`app/activities.py::amend`) is ALSO its own state, `'not-checked'`, never folded into
'none'. Before this fix it fell through to 'none' because only "model_unavailable" was
checked for incompleteness, so an amendment whose lexicon floor never ran rendered
identically to a scan that ran and found nothing — the exact "reassuring 'none'" failure
this module's own docstring already warns against, just for a second scan_status value."""

from app.models import SafetyDetection


def safety_receipt_state(
    rows: list[SafetyDetection], scan_status: str, review_acknowledged: bool = False
) -> str:
    rows = list(rows)
    scan_incomplete = scan_status == "model_unavailable" and not review_acknowledged
    if any(not r.acknowledged for r in rows):
        return "needs-review"
    if scan_status == "not_run":
        return "not-checked"
    if scan_incomplete:
        return "incomplete"
    if rows:
        return "reviewed"
    return "none"


def assemble_safety(
    rows: list[SafetyDetection], scan_status: str, review_acknowledged: bool = False
) -> dict:
    # rows is already a list (per type hint); safety_receipt_state does its own
    # list(...) so it stays safe to call directly with a generator elsewhere.
    detections = [{
        "id": str(r.id), "category": r.category, "span_text": r.span_text,
        "in_note": r.in_note, "acknowledged": r.acknowledged,
    } for r in rows]
    # `scan_incomplete` is surfaced INDEPENDENTLY of `receipt_state`: when the model pass
    # fails but the deterministic lexicon floor still found detections, `receipt_state`
    # resolves to `needs-review`/`reviewed` (rows exist), which would otherwise mask the
    # fact that the scan itself never finished — leaving the note unsignable through the
    # UI (the server's sign gate 409s on `model_unavailable && not review_acknowledged`
    # regardless of receipt_state, but the review-acknowledge affordance only rendered
    # under `receipt_state === 'incomplete'`, which is never true when rows exist). Both
    # the API and the UI gate/affordance must key on this flag, not on `receipt_state`.
    scan_incomplete = scan_status == "model_unavailable" and not review_acknowledged
    return {
        "receipt_state": safety_receipt_state(rows, scan_status, review_acknowledged),
        "scan_incomplete": scan_incomplete,
        "counts": {
            "total": len(rows),
            "acknowledged": sum(1 for r in rows if r.acknowledged),
            "not_in_note": sum(1 for r in rows if not r.in_note),
        },
        "detections": detections,
    }
