# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import asyncio
import json

import httpx
import pytest
import respx
from conftest import _env

from app.config import settings
from app.generation.attribution import AttributedSpan, detect_attributions
from app.generation.targets import build_target
from app.generation.verification import SourceDoc, verify_spans


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _span(t):
    return AttributedSpan(text=t, kind="cue_verb", target_text=t)


def test_judge_disabled_marks_unresolved_unverified():
    spans = [_span("a fabricated ten-year history of psychosis")]
    sources = [SourceDoc("This session", "we discussed sleep")]
    results = asyncio.run(verify_spans(spans, sources, judge_enabled=False))
    assert results[0].result == "unverified"
    assert results[0].source_ref is None


@respx.mock
def test_judge_partial_yields_partial():
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("VERDICT: partial\nCONFIDENCE: medium")
    )
    spans = [_span("longstanding difficulty trusting others")]
    sources = [SourceDoc("Profile: Relevant history", "interpersonal wariness noted")]
    results = asyncio.run(verify_spans(spans, sources, judge_enabled=True))
    assert results[0].result == "partial" and results[0].stage == "judge"
    assert results[0].confidence == "medium"


@respx.mock
def test_judge_no_yields_unverified():
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("VERDICT: no\nCONFIDENCE: high")
    )
    spans = [_span("a claim absent from the record")]
    sources = [SourceDoc("This session", "unrelated content")]
    results = asyncio.run(verify_spans(spans, sources, judge_enabled=True))
    assert results[0].result == "unverified" and results[0].stage == "judge"


@respx.mock
def test_judge_gateway_error_yields_unverified():
    # honest degradation: if the judge gateway call fails outright, the span must
    # never be manufactured into a green/verified result -- it stays unverified.
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=httpx.Response(500, text="err")
    )
    spans = [_span("a claim the judge never gets to evaluate")]
    sources = [SourceDoc("This session", "unrelated content")]
    results = asyncio.run(verify_spans(spans, sources, judge_enabled=True))
    assert results[0].result == "unverified" and results[0].stage == "judge"


@respx.mock
def test_judge_unparseable_verdict_yields_unverified():
    # honest degradation: an unparseable verdict from the judge model must not be
    # treated as an implicit "yes" -- it stays unverified, never verified.
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("I think it is fine")
    )
    spans = [_span("a claim with a garbled judge response")]
    sources = [SourceDoc("This session", "unrelated content")]
    results = asyncio.run(verify_spans(spans, sources, judge_enabled=True))
    assert results[0].result == "unverified" and results[0].stage == "judge"


def test_deterministic_hit_never_calls_judge():
    # exact match resolves in Stage 1 -> judge_enabled irrelevant, no gateway needed
    spans = [_span("stopped my medication")]
    sources = [SourceDoc("This session", "I stopped my medication")]
    results = asyncio.run(verify_spans(spans, sources, judge_enabled=True))
    assert results[0].stage == "exact" and results[0].result == "verified"


@pytest.mark.anyio
@respx.mock
async def test_judge_call_carries_the_cloud_target():
    # A span that fails exact+tolerant forces the judge; assert the judge's /v1/infer
    # body carries the cloud model + known_entities (the judge prompt is PHI-bearing).
    # The verdict text is irrelevant here — we only assert the outbound body.
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("no")
    )
    spans = detect_attributions('The client reported "an utterly novel unmatched phrase".')
    sources = [SourceDoc("This session", "nothing matching here")]
    target = build_target("gpt-oss:120b-cloud", "session_note",
                          {"name": "Jordan Vance", "identifier": "M1", "date_of_birth": None})
    await verify_spans(spans, sources, judge_enabled=True, target=target)

    assert route.called
    body = json.loads(route.calls.last.request.content.decode())
    assert body["model"] == "gpt-oss:120b-cloud"
    assert "Jordan Vance" in body["known_entities"]
