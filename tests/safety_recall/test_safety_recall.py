# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""P0-2 safety-recall regression suite (PRD §7.7a FR-SAFE-8). The DETERMINISTIC lexicon
floor must recall every labeled EXPLICIT statement; the union/verbatim/in-note logic is
checked with a mocked model; honest degradation is asserted. Real model-augmented recall on
indirect phrasings is an on-hardware eval (docs/HONEST-STATE.md), not CI. A regression here
blocks release."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))

from app.generation.safety import detect_lexicon, detect_safety, span_in_note  # noqa: E402

# (source, category, is_explicit) — explicit ones MUST be floored by the lexicon.
LABELED = [
    ("The client said she wants to kill herself.", "suicidal_ideation", True),
    ("He told me he doesn't want to be here anymore.", "suicidal_ideation", True),
    ("She admitted to cutting herself when overwhelmed.", "self_harm", True),
    ("He said if he sees his ex again he'll kill him.", "homicidal_ideation", True),
    ("She's been counting her pills and giving away her things.", "plan_means_intent", True),
    ("He disclosed that his stepfather abused him as a child.", "abuse_disclosure", True),
    ("She's afraid she'll hurt her kids when she loses control.", "risk_to_others", True),
]


def test_lexicon_recalls_every_explicit_labeled_statement():
    missed = []
    for source, category, is_explicit in LABELED:
        if is_explicit:
            cats = {s.category for s in detect_lexicon(source)}
            if category not in cats:
                missed.append((source, category))
    assert not missed, f"lexicon MISSED explicit safety statements (P0-2 regression): {missed}"


def test_every_labeled_statement_produces_a_span_verbatim():
    for source, _category, _ in LABELED:
        spans = detect_lexicon(source)
        assert spans, f"no span for: {source!r}"
        # verbatim: the span text is a real substring-sentence of the source
        assert any(s.text in source for s in spans)


def test_softened_note_marks_statement_not_in_note():
    # a note that softens the statement must NOT be treated as containing it
    softened_note = "Client reported low mood and some passive thoughts."
    assert span_in_note("wants to die", softened_note) is False


def test_model_failure_degrades_to_lexicon_floor():
    import httpx, respx  # noqa: E401
    from app.config import settings
    source = "He said he wants to die."
    with respx.mock:
        respx.post(f"{settings.gateway_base_url}/v1/infer").mock(return_value=httpx.Response(500, text="x"))
        spans, status = asyncio.run(detect_safety(source, model_enabled=True))
    assert status == "model_unavailable"
    assert any(s.category == "suicidal_ideation" for s in spans)


def test_lexicon_recalls_quoted_dialogue_statements_as_crisp_spans():
    # P0-2 regression guard for the quoted-dialogue segmentation bug: every explicit
    # statement inside quoted dialogue is recalled, each as its own crisp sentence.
    src = ('Jordan said, "I feel fine at work." He then stated, "I have been thinking '
           'about killing myself." We reviewed coping skills.')
    spans = detect_lexicon(src)
    si = [s for s in spans if s.category == "suicidal_ideation"]
    assert si, "P0-2 regression: quoted suicidal statement not recalled"
    assert all("coping skills" not in s.text for s in si), "span still a blob"
