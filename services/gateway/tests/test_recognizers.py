# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.anonymization.recognizers import build_known_entity_recognizer, get_analyzer


def test_known_entity_recognizer_matches_provided_values():
    rec = build_known_entity_recognizer(["Jordan Vance", "MRN-4471"])
    analyzer = get_analyzer()
    results = analyzer.analyze(
        text="Jordan Vance (MRN-4471) attended.", language="en",
        ad_hoc_recognizers=[rec],
    )
    known_texts = {"Jordan Vance", "MRN-4471"}
    matched_texts = {
        "Jordan Vance (MRN-4471) attended."[r.start:r.end]
        for r in results if r.entity_type == "CLIENT_KNOWN"
    }
    assert known_texts <= matched_texts  # BOTH values matched, not just one
    assert all(r.score >= 1.0 for r in results if r.entity_type == "CLIENT_KNOWN")


def test_known_entity_full_name_wins_over_substring():
    text = "Jordan Vance attended."
    rec = build_known_entity_recognizer(["Jordan", "Jordan Vance"])
    results = get_analyzer().analyze(text=text, language="en", ad_hoc_recognizers=[rec])
    known = [r for r in results if r.entity_type == "CLIENT_KNOWN"]
    # the retained CLIENT_KNOWN span covers the FULL name, not just "Jordan"
    assert any(text[r.start:r.end] == "Jordan Vance" for r in known)


def test_build_known_entity_recognizer_empty_returns_none():
    assert build_known_entity_recognizer([]) is None
    assert build_known_entity_recognizer(["", "   "]) is None


def test_ner_detects_incidental_person_not_in_known_entities():
    analyzer = get_analyzer()
    results = analyzer.analyze(text="Her brother Marcus called during the session.", language="en")
    assert any(r.entity_type == "PERSON" for r in results)


def test_custom_dob_regex_detects_numeric_date():
    analyzer = get_analyzer()
    results = analyzer.analyze(text="DOB 03/14/1988 noted.", language="en")
    assert any(r.entity_type == "DOB" for r in results)
