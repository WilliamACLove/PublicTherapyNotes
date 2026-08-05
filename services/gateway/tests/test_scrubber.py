# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.anonymization.scrubber import rehydrate, scrub, verify_clean


def test_scrub_masks_known_entity_and_is_reversible():
    r = scrub("Jordan Vance said hello.", known_entities=["Jordan Vance"])
    assert "Jordan Vance" not in r.masked_text
    assert any(ph in r.masked_text for ph in r.reverse_map)
    # restoring every placeholder yields the original
    restored = r.masked_text
    for ph, original in r.reverse_map.items():
        restored = restored.replace(ph, original)
    assert restored == "Jordan Vance said hello."


def test_scrub_stable_placeholder_for_repeat_mentions():
    r = scrub("Jordan called. Jordan left.", known_entities=["Jordan"])
    # the same original -> the same single placeholder, mentioned twice
    assert len(r.reverse_map) == 1
    ph = next(iter(r.reverse_map))
    assert r.masked_text.count(ph) == 2


def test_scrub_incomplete_known_entities_still_masks_full_name():
    # known_entities is incomplete ("Jordan" not "Jordan Vance"): the overlapping NER
    # PERSON span must not be dropped -- the full name is masked, no surname fragment leaks.
    r = scrub("Jordan Vance said hello.", known_entities=["Jordan"])
    assert "Jordan" not in r.masked_text
    assert "Vance" not in r.masked_text


def test_verify_clean_true_when_no_residual():
    r = scrub("Jordan Vance said hello.", known_entities=["Jordan Vance"])
    assert verify_clean(r.masked_text, set(r.reverse_map)) is True


def test_verify_clean_false_when_identifier_survives():
    # a masked text that still contains an obvious identifier must fail the re-scan
    assert verify_clean("Contact me at jane.doe@example.com", placeholders=set()) is False


def test_verify_clean_catches_surviving_known_value():
    # A KNOWN identifier that no built-in recognizer would flag (an MRN), left in the text,
    # must be caught by verify_clean when known_entities is supplied -- defense in depth.
    assert verify_clean("record MRN-4471 on file", placeholders=set(), known_entities=["MRN-4471"]) is False
    # ...and with no known_entities the built-ins alone may not catch it (bound is honest):
    # (we don't assert the True case here, since built-in behavior for MRN is not guaranteed)


def test_verify_clean_true_for_masked_text_ending_in_a_placeholder():
    # Regression (found by the M1.1b-2 on-hardware cloud round-trip): verify_clean
    # neutralized OUR placeholders by substituting a capital "X", and Presidio reads a
    # sentence-final "X." as a PERSON initial -> a PHANTOM residual -> false refusal on
    # essentially any note ending in a masked entity. The neutralizer must not itself
    # synthesize a detectable entity. A real two-entity note whose last token is masked:
    r = scrub("Jordan Vance attended the session today.", known_entities=["Jordan Vance"])
    assert "Jordan Vance" not in r.masked_text and "today" not in r.masked_text  # both masked
    assert sum(r.entity_counts.values()) == 2  # sanity: two entities were actually redacted
    assert verify_clean(r.masked_text, set(r.reverse_map), ["Jordan Vance"]) is True


def test_verify_clean_true_for_single_trailing_placeholder():
    # Even ONE masked entity at the end of a sentence ("... [DATE_TIME_1].") must not be
    # turned into a phantom PERSON by the neutralizer.
    r = scrub("The next appointment is today.", known_entities=[])
    assert "today" not in r.masked_text
    assert verify_clean(r.masked_text, set(r.reverse_map)) is True


def test_verify_clean_still_catches_residual_beside_a_placeholder():
    # The fix must NOT weaken detection: the neutralizer only touches OUR placeholders, so
    # a real name surviving next to one is still caught (fail-closed preserved).
    assert verify_clean("[DATE_TIME_1]. Jordan Vance also attended.",
                        placeholders={"[DATE_TIME_1]"}) is False


def test_rehydrate_restores_placeholder_split_across_chunks():
    reverse_map = {"[PERSON_1]": "Jane"}
    chunks = ["Hi [PER", "SON_1] there"]
    out = "".join(rehydrate(chunks, reverse_map))
    assert out == "Hi Jane there"


def test_rehydrate_passes_through_plain_text():
    assert "".join(rehydrate(["no ", "placeholders ", "here"], {})) == "no placeholders here"


def test_rehydrate_holds_dangling_placeholder_past_unrelated_closed_bracket():
    # a dangling split placeholder must NOT be flushed just because a later, unrelated
    # closed bracket ([1]) appears in the same buffer.
    reverse_map = {"[PERSON_1]": "Jane"}
    chunks = ["Note [PERSON_1", "] then [1] see below"]
    out = "".join(rehydrate(chunks, reverse_map))
    assert out == "Note Jane then [1] see below"
    assert "[PERSON_1" not in out  # the raw placeholder token never leaks into the output


def test_scrub_entity_counts_populated():
    r = scrub("Jordan Vance said hello.", known_entities=["Jordan Vance"])
    assert sum(r.entity_counts.values()) == len(r.reverse_map)
    assert all(isinstance(v, int) and v >= 1 for v in r.entity_counts.values())


def test_merge_is_deterministic_when_two_recognizers_tie_on_the_same_span():
    """Two recognizers can claim the identical span at the identical score -- Presidio's
    DateRecognizer and our PostalCodeRecognizer both claim a bare 5-digit number. The
    engine returns tied results in a DIFFERENT ORDER from process to process, so the
    placeholder type was decided by luck: the same note masked to `[DATE_TIME_1]` in one
    run and `[POSTAL_CODE_1]` in the next (measured 2026-08-03, 4 flips in 6 runs).

    Masking and the redaction COUNT were never affected -- only the label. But that label
    is rendered to the therapist in the "What the AI saw" audit panel, so the same note
    produced two different audit records. Ties resolve by entity type now, so it doesn't.
    """
    from presidio_analyzer import RecognizerResult

    from app.anonymization.scrubber import _merge_overlapping

    def merged(results):
        return [(s.entity_type, s.start, s.end) for s in _merge_overlapping(results)]

    date = RecognizerResult("DATE_TIME", 20, 25, 0.85)
    postal = RecognizerResult("POSTAL_CODE", 20, 25, 0.85)
    assert merged([date, postal]) == merged([postal, date])
