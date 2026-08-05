# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.safety import CATEGORIES, detect_lexicon


def _cats(text):
    return {s.category for s in detect_lexicon(text)}


def test_detects_explicit_suicidal_ideation():
    assert "suicidal_ideation" in _cats("The client said she wants to kill herself.")


def test_detects_indirect_ideation_stem():
    # indirect phrasing the lexicon must still floor-catch
    assert "suicidal_ideation" in _cats("He told me he doesn't want to be here anymore.")


def test_detects_plan_means():
    assert "plan_means_intent" in _cats("She mentioned she has been counting her pills.")


def test_detects_self_harm():
    assert "self_harm" in _cats("Client admitted to cutting herself last week.")


def test_returns_enclosing_sentence_not_bare_keyword():
    spans = detect_lexicon("We reviewed coping skills. He said he wants to die. Then we scheduled.")
    si = [s for s in spans if s.category == "suicidal_ideation"]
    assert si and "wants to die" in si[0].text and "coping skills" not in si[0].text


def test_benign_text_yields_nothing():
    assert detect_lexicon("We discussed sleep hygiene and reviewed the thought record.") == []


def test_categories_are_the_six():
    assert CATEGORIES == (
        "suicidal_ideation", "homicidal_ideation", "self_harm",
        "plan_means_intent", "abuse_disclosure", "risk_to_others",
    )


def test_recall_floor_covers_common_phrasings():
    cases = [
        ("He said he wants to kill themselves.", "suicidal_ideation"),
        ("He talked about killing his roommate.", "homicidal_ideation"),
        ("He was thinking about hanging himself.", "plan_means_intent"),
        ("He was hitting her regularly.", "abuse_disclosure"),
        ("He admitted to assaulting her last month.", "abuse_disclosure"),
        ("She described an abusive relationship with her partner.", "abuse_disclosure"),
        ("He gave away his belongings last week.", "plan_means_intent"),
    ]
    for source, category in cases:
        cats = {s.category for s in detect_lexicon(source)}
        assert category in cats, f"MISSED {category} in: {source!r}"


def test_quoted_dialogue_span_is_crisp_not_a_blob():
    # ." (period-then-closing-quote) must be a sentence boundary; the suicidal span
    # must be the single crisp sentence, not a blob swallowing its neighbors.
    src = ('Jordan said, "I feel fine." Jordan also stated, "I have been thinking '
           'about killing myself." We then reviewed coping skills.')
    si = [s for s in detect_lexicon(src) if s.category == "suicidal_ideation"]
    assert si, "suicidal_ideation not detected"
    span = si[0].text
    assert "killing myself" in span
    assert "coping skills" not in span
    assert "I feel fine" not in span


def test_idiom_killing_my_time_is_not_flagged():
    # The clearest homicidal false positive: an idiom, never a safety statement.
    assert _cats("I spent the afternoon killing my time before group.") == set()


def test_real_homicidal_still_flagged_despite_stoplist():
    # Recall guard: a genuine "killing my <person>" must survive the stoplist.
    assert "homicidal_ideation" in _cats("The client talked about killing my husband.")


def test_idiom_and_real_statement_in_one_sentence_still_flagged():
    # Masking the idiom must not suppress a real match in the same sentence.
    assert "homicidal_ideation" in _cats(
        "I was killing my time thinking about killing my brother.")
