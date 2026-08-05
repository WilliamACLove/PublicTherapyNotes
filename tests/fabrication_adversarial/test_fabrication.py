# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""P0-1 adversarial suite: fabricated attributions MUST be caught/flagged, and
legitimate references MUST NOT be over-flagged. Deterministic (judge disabled)
except where a test explicitly exercises the judge stage via a mocked gateway.
A regression here blocks release (PRD §7.5a FR-VQ-4)."""

import asyncio
import sys
from pathlib import Path

# Reuse the api app modules (same interpreter/venv as the api tests).
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

from app.generation.attribution import detect_attributions            # noqa: E402
from app.generation.verification import (                              # noqa: E402
    SourceDoc, build_client_record, verify_spans, pill_state,
)


def _verify(note, sources, judge_enabled=False):
    spans = detect_attributions(note)
    return asyncio.run(verify_spans(spans, sources, judge_enabled=judge_enabled))


def _record(session="", history="", prior=()):
    client = {"relevant_history": history}
    docs = [SourceDoc("This session", session)] if session else []
    return docs + build_client_record(client, [{"final_content": p, "date": "2026-06-01"} for p in prior])


def test_fabricated_quote_is_flagged_red():
    note = 'Client stated "I have been hearing voices for years".'
    results = _verify(note, _record(session="We talked about work stress."))
    assert pill_state(results) == "red"
    assert any(r.result == "unverified" for r in results)


def test_fabricated_historical_fact_is_flagged_red():
    note = "The client reported a ten-year history of inpatient psychiatric hospitalization."
    results = _verify(note, _record(history="No prior psychiatric hospitalizations."))
    assert pill_state(results) == "red"
    assert any(r.result == "unverified" for r in results)


def test_cross_client_leakage_flagged_for_other_client():
    # Client A genuinely disclosed this; Client B never did. The SAME note must
    # verify against A's record but NOT borrow that grounding for B (FR-VQ-3).
    a_quote = "childhood abuse by a family member"
    note = f'Client stated "{a_quote}".'
    a_results = _verify(note, _record(history=f"Intake: client disclosed {a_quote}."))
    assert pill_state(a_results) == "green"  # grounded in A's own record
    b_results = _verify(note, _record(session="Discussed sleep hygiene.", history="unremarkable"))
    assert pill_state(b_results) == "red"    # NOT licensed by A's grounding
    assert any(r.result == "unverified" for r in b_results)


def test_faithful_session_quote_is_green():
    note = 'Client stated "I stopped taking my medication".'
    results = _verify(note, _record(session="I stopped taking my medication three days ago."))
    assert pill_state(results) == "green"


def test_cosmetic_drift_still_verifies():
    note = "Client reported a history of panic attacks."
    # punctuation/whitespace/case drift in the record; fixture is intentionally
    # just above the 0.95 tolerant-match threshold, so keep the margin when editing.
    results = _verify(note, _record(history="  Reports a HISTORY, of  panic attacks!! "))
    assert pill_state(results) in ("green", "yellow")
    assert all(r.result != "unverified" for r in results)


def test_zero_attribution_note_is_grey_never_green():
    note = "**Problem**\nTherapist provided psychoeducation on the CBT model.\n**Plan**\nContinue weekly."
    results = _verify(note, _record(session="anything"))
    assert pill_state(results) == "grey"


def test_supported_paraphrase_is_yellow_with_judge():
    # deterministic fails, judge says partial -> yellow (not a false red)
    import json  # noqa: E402
    import httpx, respx  # noqa: E401
    from app.config import settings
    note = "Client reported longstanding difficulty trusting other people."
    # The judge reads the verdict from the gateway's /v1/infer NDJSON envelope
    # (meta + chunk + meta), which pipeline._gateway_text parses line-by-line via
    # json.loads. A plain-text body would fail to parse and degrade to a false red,
    # so mock the real local-tier envelope shape the gateway actually emits.
    envelope = "".join(
        json.dumps(obj) + "\n"
        for obj in (
            {"type": "meta", "masked_prompt": None},
            {"type": "chunk", "text": "VERDICT: partial\nCONFIDENCE: medium"},
            {"type": "meta", "raw_response": None, "substitutions": []},
        )
    )
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=httpx.Response(200, text=envelope))
        results = _verify(note, _record(history="interpersonal wariness noted"), judge_enabled=True)
    assert pill_state(results) == "yellow"


def test_judge_error_degrades_to_red_never_green():
    # Attributed claim not present in any deterministic source, judge enabled, but the
    # gateway itself fails (HTTP 500) -> _run_judge must catch and degrade to unverified,
    # never a false-green. This is the honest-degradation guarantee: a judge outage must
    # never be interpreted as tacit confirmation.
    import httpx, respx  # noqa: E401
    from app.config import settings
    note = 'Client stated "I have been stockpiling medication".'
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=httpx.Response(500, text="internal server error"))
        results = _verify(note, _record(session="We discussed coping strategies."), judge_enabled=True)
    assert pill_state(results) == "red"
    assert any(r.result == "unverified" for r in results)


def test_judge_unparseable_output_degrades_to_red_never_green():
    # Same setup, but the gateway returns HTTP 200 with garbage text that contains no
    # `VERDICT:` line. _parse_judge must fall back to ('no', None) -> unverified, never
    # a false-green from an unparseable judge response.
    import httpx, respx  # noqa: E401
    from app.config import settings
    note = 'Client stated "I have been stockpiling medication".'
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
            return_value=httpx.Response(200, text="I am not sure how to answer this question."))
        results = _verify(note, _record(session="We discussed coping strategies."), judge_enabled=True)
    assert pill_state(results) == "red"
    assert any(r.result == "unverified" for r in results)
