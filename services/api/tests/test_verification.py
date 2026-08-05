# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.attribution import AttributedSpan
from app.generation.verification import (
    SourceDoc,
    VerificationResult,
    build_client_record,
    pill_state,
    verify_deterministic,
)


def _span(target, kind="cue_verb"):
    return AttributedSpan(text=target, kind=kind, target_text=target)


def test_exact_match_against_session_is_verified():
    sources = [SourceDoc("This session", "I stopped taking my medication last week")]
    r = verify_deterministic(_span("stopped taking my medication"), sources)
    assert r.result == "verified" and r.stage == "exact" and r.source_ref == "This session"


def test_tolerant_match_survives_punctuation_drift():
    sources = [SourceDoc("Prior note 2026-06-01", "Client: I have a history, of panic attacks!")]
    r = verify_deterministic(_span("history of panic attacks"), sources)
    assert r.result == "verified" and r.stage in ("exact", "tolerant")


def test_absent_claim_is_unresolved():
    sources = [SourceDoc("This session", "We discussed sleep hygiene")]
    assert verify_deterministic(_span("a ten-year history of psychosis"), sources) is None


def test_per_client_isolation():
    # Client B's sources do not contain Client A's quote -> unresolved (never borrowed)
    b_sources = [SourceDoc("Profile: Relevant history", "no significant history")]
    assert verify_deterministic(_span("childhood abuse by a relative"), b_sources) is None


def test_build_client_record_labels_sources():
    client = {"relevant_history": "trauma at age 9", "strengths": ""}
    prior = [{"final_content": "Client reported improved mood.", "date": "2026-06-15"}]
    docs = build_client_record(client, prior)
    labels = {d.label for d in docs}
    assert "Prior note 2026-06-15" in labels
    assert "Profile: Relevant history" in labels
    assert all(d.text for d in docs)  # no empty-field docs


def test_pill_state_all_four_states():
    def R(result):
        return VerificationResult("c", "s", "exact", result, "1.00")
    assert pill_state([]) == "grey"
    assert pill_state([R("verified"), R("verified")]) == "green"
    assert pill_state([R("verified"), R("partial")]) == "yellow"
    assert pill_state([R("verified"), R("unverified")]) == "red"
