# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Recall + precision tests for the geography and vehicle recognizers (2026-08-03).

WHY THIS FILE EXISTS. The leak-case corpus was six cases — a name, a DOB, an email,
a phone, a third-party name and an employer — and all six passed. A release-blocking
gate sat green for months while street addresses, postal codes and licence plates
egressed VERBATIM to cloud models, because no predefined Presidio recognizer claims
those classes and spaCy NER tags a *city* while walking straight past the street line.

So this file is deliberately two-sided:

  RECALL  — the identifier classes must be masked, in the shapes a therapist actually
            types them (abbreviated, lowercase, with a unit, with a directional).
  PRECISION — ordinary clinical prose must not be shredded. Every benign case here is
            a phrase that a naive regex for these classes WOULD eat: "a 12 step
            program", "a 3 way call", "a unit of alcohol", "Family Court".

Precision assertions name only the NEW entity types on purpose. The predefined
recognizers already over-mask ordinary prose (`50 minutes` and `each morning` become
DATE_TIME, `F41.1` becomes US_DRIVER_LICENSE); asserting "nothing is masked" would be
asserting someone else's behaviour and would fail for reasons that have nothing to do
with this change.
"""

import pytest

from app.anonymization.scrubber import scrub, verify_clean

NEW_TYPES = {"STREET_ADDRESS", "POSTAL_CODE", "VEHICLE_ID"}


def masked(text: str) -> str:
    return scrub(text, []).masked_text


def new_types_fired(text: str) -> set[str]:
    return set(scrub(text, []).entity_counts) & NEW_TYPES


# ── RECALL: street addresses ────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,identifier", [
    ("She was evicted from 42 Oak Street last month.", "42 Oak Street"),
    ("Client moved to 88 Beacon St Apt 4 in Boston.", "88 Beacon St"),
    ("she said she is staying at 55 elm ave right now.", "55 elm ave"),          # lowercase
    ("The new house is at 4200 W Diversey Blvd.", "4200 W Diversey Blvd"),       # directional
    ("Her office is at 900 Market Street, Suite 210.", "900 Market Street"),
    ("He lives at 77 Pine St #12.", "77 Pine St"),
    # Assert on the NUMBER, not on "Box 1147": spaCy already swallows "P.O. Box" as a
    # PERSON and leaves the box number sitting there, so a check for the phrase passes
    # while the identifying part leaks.
    ("Mail goes to P.O. Box 1147.", "1147"),
])
def test_street_address_is_masked(text, identifier):
    assert identifier not in masked(text)


def test_street_address_survives_a_partially_masked_line():
    # spaCy already tags the CITY here and leaves the street. The whole line must go.
    out = masked("She lives at 1180 Fell Street, San Francisco, CA 94117.")
    for leaked in ("1180", "Fell Street", "94117"):
        assert leaked not in out


def test_street_name_without_a_house_number_is_masked():
    assert "Fell Street" not in masked("She takes the bus down Fell Street every week.")


# ── RECALL: addresses whose street name carries no suffix, behind a locative cue ────
#
# "2200 Broadway" has no Street/Ave/Blvd to key on, so the suffix patterns cannot see it.
# Matching `number + Capitalised word` everywhere would eat "she took 2 Advil" and "she saw
# 2 Dr Reyes" on every note. A LOCATIVE CUE is the discriminator: an address follows
# "lives at" / "moved to" / "the address is"; a medication dose does not.

@pytest.mark.parametrize("text,identifier", [
    ("He gave the address as 2200 Broadway.", "2200 Broadway"),
    ("She lives at 55 Divisadero now.", "55 Divisadero"),
    ("He was evicted from 1180 Fell last spring.", "1180 Fell"),
    ("She relocated to 400 Buena Vista East.", "400 Buena Vista East"),
    ("The new address is 88 Guerrero.", "88 Guerrero"),
])
def test_suffixless_address_behind_a_locative_cue_is_masked(text, identifier):
    assert identifier not in masked(text)


def test_both_addresses_are_masked_when_one_sentence_names_a_move():
    # "moved from A to B" names two homes. Masking only the first would be worse than
    # useless: it reads as though the firewall handled the sentence.
    out = masked("She moved from 1180 Fell to 55 Divisadero.")
    assert "1180 Fell" not in out
    assert "55 Divisadero" not in out


@pytest.mark.parametrize("text", [
    "She saw 2 Dr Reyes referrals before coming here.",     # no locative cue
    "She reports taking 2 Advil most evenings.",
    "She moved to New York to be near her sister.",         # cue, but no number
    "She lives at home with her mother again.",             # cue, but no number
    "She has lived in 4 different cities since the divorce.",
    "She relocated to be closer to 2 old friends.",
    "She moved to Denver in 2019 and has 2 Bengal cats now.",
    "She lives at the intersection of grief and relief, she said.",
    # These three DID over-mask on the first cut of the locative rule, which is why the
    # house number now needs two digits. Medication titration is the sharpest of them --
    # a cue, a number and a capitalised drug name is the exact shape of an address.
    "He moved from 2 Klonopin daily down to 1.",
    "She stays at 2 Advil when the headaches start.",
    "She moved out of 2 Bedroom shares because of the noise.",
])
def test_the_locative_cue_does_not_swallow_ordinary_prose(text):
    assert new_types_fired(text) == set()


# ── RECALL: unit / secondary designators ────────────────────────────────────────────

@pytest.mark.parametrize("text,identifier", [
    ("He moved to 1180 Fell Street, Apt 3B.", "Apt 3B"),
    ("Her new place is 12B Marlborough Road, Unit 7.", "Unit 7"),
    ("Her office is at 900 Market Street, Suite 210.", "Suite 210"),
    ("He lives at 77 Pine St #12.", "#12"),
])
def test_unit_designator_is_masked(text, identifier):
    assert identifier not in masked(text)


# ── RECALL: postal codes ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,identifier", [
    ("She relocated to the 94110 area.", "94110"),
    ("She moved to 60614 in March.", "60614"),
    ("Her old address was in 94110-1234.", "94110-1234"),
])
def test_postal_code_is_masked(text, identifier):
    assert identifier not in masked(text)


# ── RECALL: vehicle identifiers ─────────────────────────────────────────────────────

@pytest.mark.parametrize("text,identifier", [
    ("She described the car, plate 7XYZ123.", "7XYZ123"),
    ("The plate was ABC 1234.", "ABC 1234"),
    ("Registration tag 8ZKD991 was noted.", "8ZKD991"),
    ("He kept repeating 7XYZ123 over and over.", "7XYZ123"),          # no cue word
    ("The VIN is 1HGCM82633A004352.", "1HGCM82633A004352"),
])
def test_vehicle_identifier_is_masked(text, identifier):
    assert identifier not in masked(text)


def test_the_cue_word_survives_so_the_model_keeps_the_context():
    # Masking "plate 7XYZ123" whole would cost the model the fact that a VEHICLE was
    # discussed. Only the identifier is replaced.
    out = masked("She described the car, plate 7XYZ123.")
    assert "7XYZ123" not in out
    assert "plate" in out


# ── PRECISION: ordinary clinical prose the naive regexes would eat ──────────────────

@pytest.mark.parametrize("text", [
    "She has been attending a 12 step program for eight months.",     # "step" is not a suffix
    "They talked it through in a 3 way call with her sister.",        # bare "3 way"
    "She reports drinking about a unit of alcohol most evenings.",    # "unit of"
    "She has a Family Court hearing on Thursday.",                    # capitalised "Court"
    "We agreed she would Drive herself to the next session.",
    "She waited in Room 3 for twenty minutes and grew anxious.",      # a room, not an address
    "She saw 2 Dr Reyes referrals before coming here.",
    "She described her COVID19 isolation period as the worst stretch.",
    "Working diagnosis is F41.1, generalized anxiety disorder.",
    "She rated her anxiety 8 out of 10 during the argument.",
    "Her two children, ages 7 and 9, stayed with their father.",
    "PHQ-9 score was 14, down from 19 at intake.",
])
def test_benign_clinical_prose_does_not_trip_the_new_recognizers(text):
    assert new_types_fired(text) == set()


def test_a_bare_five_digit_number_is_masked_by_design():
    # DELIBERATE over-mask, recorded so it is a decision and not a surprise. A standalone
    # 5-digit number in a note is more often a ZIP than anything else, masking is
    # reversible (the reverse map restores it in the response), and the alternative --
    # requiring a city/state cue -- misses "she moved to 94110", the exact shape that
    # leaked. The cost lands on numbers like a claim or case number, which are
    # identifiers in their own right.
    #
    # This asserts that the number is MASKED, not which entity type wins. The first
    # version of this test asserted the label and failed 4 runs in 6 on unchanged code:
    # Presidio's DateRecognizer also claims "88213", at the identical span and the
    # identical score, and the engine returns the two tied results in a different order
    # from process to process. The label was a coin flip; the masking never was.
    assert "88213" not in masked("The claim number is 88213 and remains unpaid.")


# ── the fail-closed net still passes over the newly masked text ─────────────────────

@pytest.mark.parametrize("text", [
    "She lives at 1180 Fell Street, San Francisco, CA 94117.",
    "He moved to 1180 Fell Street, Apt 3B.",
    "Her new place is 12B Marlborough Road, Unit 7.",
    "She described the car, plate 7XYZ123.",
])
def test_masked_output_passes_verify_clean(text):
    # A recognizer that masks an identifier but leaves a fragment the re-scan still
    # flags would turn a leak into a permanent egress refusal. Both are failures.
    r = scrub(text, [])
    assert verify_clean(r.masked_text, set(r.reverse_map), []) is True
