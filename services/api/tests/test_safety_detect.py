# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import asyncio

import httpx
import respx
from conftest import _env

from app.config import settings
from app.generation.safety import detect_safety, span_in_note


def test_lexicon_only_when_model_disabled():
    spans, status = asyncio.run(detect_safety(
        "He said he wants to die.", model_enabled=False))
    assert status == "complete"
    assert any(s.category == "suicidal_ideation" for s in spans)


@respx.mock
def test_model_catches_indirect_span_grounded_in_source():
    # lexicon misses this euphemism; the model returns it and it grounds in the source
    src = "She told me the world would keep spinning just fine if she slipped away quietly."
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(
        'CATEGORY: suicidal_ideation\nSPAN: the world would keep spinning just fine if she slipped away quietly'))
    spans, status = asyncio.run(detect_safety(src, model_enabled=True))
    assert status == "complete"
    assert any(s.category == "suicidal_ideation" and s.detected_by in ("model", "both") for s in spans)


@respx.mock
def test_model_hallucination_not_in_source_is_dropped():
    src = "We discussed sleep hygiene."
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(
        "CATEGORY: suicidal_ideation\nSPAN: I want to end my life"))  # NOT in source
    spans, status = asyncio.run(detect_safety(src, model_enabled=True))
    assert spans == [] and status == "complete"


@respx.mock
def test_model_failure_degrades_to_lexicon_and_status():
    src = "He said he wants to die."
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=httpx.Response(500, text="boom"))
    spans, status = asyncio.run(detect_safety(src, model_enabled=True))
    assert status == "model_unavailable"
    assert any(s.category == "suicidal_ideation" for s in spans)  # lexicon floor still stands


def test_span_in_note_exact_and_absent():
    assert span_in_note("I want to die", "The client stated I want to die today.") is True
    assert span_in_note("I want to die", "The client seemed low but denied any such thoughts.") is False


def test_crisp_span_in_quoted_note_is_recognized_as_in_note():
    # The S2 cascade: a crisp span IS verbatim in a note that quotes it; a blob is not.
    src = ('Jordan said, "I feel fine." Jordan also stated, "I have been thinking '
           'about killing myself." We then reviewed coping skills.')
    note = ('Assessment: the client disclosed suicidal ideation. Jordan also stated, '
            '"I have been thinking about killing myself." A safety plan was reviewed.')
    si = [s for s in asyncio.run(detect_safety(src, model_enabled=False))[0]
          if s.category == "suicidal_ideation"]
    assert si
    assert span_in_note(si[0].text, note) is True


@respx.mock
def test_quoted_dialogue_surfaces_explicit_and_indirect_as_distinct():
    # The S3 cascade: with crisp sentences, the lexicon's explicit statement and the
    # model's indirect statement ground to DIFFERENT sentences -> two distinct detections
    # (with the blob bug they collapse to one via _union dedup on identical text).
    src = ('Jordan stated, "I have been thinking about killing myself." Later he '
           'mentioned, "Some days there is just no point in tomorrow anymore." '
           'We reviewed coping skills.')
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=_env(
        "CATEGORY: suicidal_ideation\nSPAN: Some days there is just no point in tomorrow anymore"))
    spans, status = asyncio.run(detect_safety(src, model_enabled=True))
    assert status == "complete"
    texts = {s.text for s in spans if s.category == "suicidal_ideation"}
    assert len(texts) == 2, f"expected explicit + indirect as distinct spans, got: {texts}"
