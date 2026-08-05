# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.prompts import (
    PROMPT_VERSION,
    engagement_prompt,
    modalities_prompt,
    synthesis_prompt,
)


def test_prompt_version_is_set():
    assert isinstance(PROMPT_VERSION, str) and PROMPT_VERSION


def test_synthesis_embeds_format_sections_and_inputs():
    p = synthesis_prompt("client reported anxiety", "DOB: 1990", "CBT", "engaged", "PIRP")
    assert "**Problem**" in p and "**Plan**" in p           # from format instructions
    assert "client reported anxiety" in p                   # original input present
    assert "CBT" in p and "engaged" in p                    # first-pass analyses present
    assert "DOB: 1990" in p                                 # client context present


def test_synthesis_has_antifabrication_rule():
    p = synthesis_prompt("x", "y", "m", "e", "SOAP")
    low = p.lower()
    assert "do not" in low and ("fabricate" in low or "invent" in low)
    assert "only use quotes if" in low or "quotes" in low


def test_analysis_prompts_are_isolated():
    # Pass-1 prompts must not leak note-format or treatment-plan/brainstorm scaffolding.
    for p in (modalities_prompt("x", "y"), engagement_prompt("x", "y")):
        low = p.lower()
        assert "**problem**" not in low and "treatment plan" not in low and "brainstorm" not in low
