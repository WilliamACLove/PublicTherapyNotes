# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Assemble the citation ledger + four-state pill from persisted verification rows.

Rows are the single source of truth (ADR-0005); the pill and ledger are always
derived from them on read, never stored redundantly.
"""

from app.generation.verification import pill_state
from app.models import QuotationVerification


def assemble_verification(rows: list[QuotationVerification]) -> dict:
    rows = list(rows)
    counts = {"total": len(rows), "verified": 0, "partial": 0, "unverified": 0}
    attributions = []
    for r in rows:
        if r.result in ("verified", "partial", "unverified"):
            counts[r.result] += 1
        attributions.append({
            "claim_text": r.claim_text, "source_ref": r.source_ref,
            "stage": r.stage, "result": r.result, "confidence": r.confidence,
        })
    return {"pill_state": pill_state(rows), "counts": counts, "attributions": attributions}
