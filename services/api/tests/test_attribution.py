# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.attribution import detect_attributions


def test_detects_quoted_span():
    spans = detect_attributions('Client stated "I feel hopeless" today.')
    assert any(s.kind == "quote" and s.target_text.lower() == "i feel hopeless" for s in spans)


def test_detects_cue_verb_clause():
    spans = detect_attributions("The client reported a ten-year history of panic attacks.")
    assert any(s.kind == "cue_verb" and "history of panic" in s.target_text.lower() for s in spans)


def test_excludes_clinician_observation_verbs():
    # "appeared" is the clinician's judgment, NOT an attributed client claim
    spans = detect_attributions("The client appeared anxious and guarded.")
    assert spans == []


def test_curly_quotes_detected():
    spans = detect_attributions("She said “my sleep is worse” this week.")
    quotes = [s for s in spans if s.kind == "quote"]
    cues = [s for s in spans if s.kind == "cue_verb"]
    assert len(quotes) == 1 and quotes[0].target_text.lower() == "my sleep is worse"
    assert all("my sleep is worse" not in c.target_text.lower() for c in cues)
    assert cues == []


def test_quote_inside_cue_not_double_counted():
    # "Client said 'X'" must not yield both a quote span AND a cue span for the same X
    spans = detect_attributions('Client said "I stopped my meds".')
    quote_targets = {s.target_text.lower() for s in spans if s.kind == "quote"}
    cue_targets = {s.target_text.lower().strip('"“”') for s in spans if s.kind == "cue_verb"}
    assert "i stopped my meds" in quote_targets
    assert "i stopped my meds" not in cue_targets


def test_quote_with_trailing_words_not_double_counted():
    spans = detect_attributions('She said "my sleep is worse" this week.')
    quotes = [s for s in spans if s.kind == "quote"]
    cues = [s for s in spans if s.kind == "cue_verb"]
    assert len(quotes) == 1 and quotes[0].target_text.lower() == "my sleep is worse"
    assert all("my sleep is worse" not in c.target_text.lower() for c in cues)
    assert cues == []


def test_no_attributions_returns_empty():
    spans = detect_attributions("Therapist provided psychoeducation on the CBT model.")
    assert spans == []


def test_cross_clause_word_stem_collision_keeps_both():
    note = 'Client said "tired" during check-in. The client reported increasing tiredness this week.'
    spans = detect_attributions(note)
    assert any(s.kind == "quote" and s.target_text.lower() == "tired" for s in spans)
    assert any(s.kind == "cue_verb" and "tiredness" in s.target_text.lower() for s in spans)
