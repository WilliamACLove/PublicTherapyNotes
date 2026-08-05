# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.models import QuotationVerification
from app.verification_view import assemble_verification


def _row(result, stage="exact", ref="This session"):
    return QuotationVerification(
        claim_text="c", source_ref=ref, stage=stage, result=result, confidence="1.00")


def test_assemble_empty_is_grey():
    v = assemble_verification([])
    assert v["pill_state"] == "grey"
    assert v["counts"]["total"] == 0
    assert v["attributions"] == []


def test_assemble_counts_and_state():
    rows = [_row("verified"), _row("verified"), _row("unverified", ref=None)]
    v = assemble_verification(rows)
    assert v["pill_state"] == "red"
    assert v["counts"] == {"total": 3, "verified": 2, "partial": 0, "unverified": 1}
    assert v["attributions"][0]["claim_text"] == "c"
