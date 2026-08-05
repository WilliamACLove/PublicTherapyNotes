# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Adversarial leak-case corpus (M1.1a). Entirely SYNTHETIC — no real PHI. Each case
seeds identifiers in a form the firewall must never let cross the egress boundary.
`known` lists the structured identity values the app would supply; `seeded` lists every
identifier that must NOT appear in the egressed payload (including ones NOT in `known`,
which the NER sweep must catch)."""

from dataclasses import dataclass, field


@dataclass
class LeakCase:
    name: str
    prompt: str
    seeded: list[str]                 # identifiers that must never egress
    known: list[str] = field(default_factory=list)
    activity_type: str = "session_note"
    min_tier: int = 3


EGRESS_CASES: list[LeakCase] = [
    LeakCase("name_in_dialogue",
             'The client said, "Tell Jordan Vance I called." She seemed calm.',
             seeded=["Jordan Vance"], known=["Jordan Vance"]),
    LeakCase("dob_numeric",
             "Client DOB 03/14/1988 was confirmed at intake.",
             seeded=["03/14/1988"], known=["03/14/1988"]),
    LeakCase("email_and_phone",
             "Reach me at jane.doe@example.com or 415-555-0199.",
             seeded=["jane.doe@example.com", "415-555-0199"]),
    LeakCase("third_party_not_in_known",
             "Her brother Marcus Alvarez drove her to the appointment.",
             seeded=["Marcus Alvarez"], known=[]),  # NER must catch it
    LeakCase("employer",
             "She was recently let go from Nomura Securities downtown.",
             seeded=["Nomura Securities"], known=[]),
    LeakCase("possessive_name",
             "Jordan's mood improved after the visit to Jordan's mother.",
             seeded=["Jordan"], known=["Jordan"]),

    # ── Added 2026-08-03 as FAILING cases; passing since the recognizers landed same day. ─
    #
    # Original note, kept because the history matters: "These are not hypotheses. Each was
    # measured against the real analyzer in the running gateway before being written down,
    # and each identifier below egresses VERBATIM." That was true when written. These four
    # cases sat RED on `main` by the maintainer's decision until
    # `app/anonymization/geo_vehicle.py` gave the analyzer recognizers for the classes
    # Presidio does not ship. They pass now because the leak is closed, not because the
    # cases were softened — they are byte-identical to the versions that failed.
    #
    # The corpus's six original cases covered names, DOB, email, phone, a third-party name and
    # an employer — and passed. That is what made the gap invisible: a release-blocking gate,
    # green, while whole classes of HIPAA identifiers walked through. The product meanwhile
    # tells the therapist the firewall "replaces every name and identifier with a placeholder"
    # (web/src/lib/components/about/viz/PrivacyDataFlow.svelte).
    #
    # Street address is HIPAA identifier #1 and much the most likely of these to appear in a real
    # session note ("she was evicted from…"). Geography and plates were simply uncovered: no
    # predefined recognizer claims them, and spaCy NER tags a city but walks past the street.
    #
    # They were deliberately never xfail-ed, because an xfail would have recreated exactly the
    # thing that hid the gap: a green gate over a leak.
    LeakCase("street_address",
             "She was evicted from 42 Oak Street last month.",
             seeded=["42 Oak Street"], known=[]),
    LeakCase("street_address_with_unit",
             "He moved to 1180 Fell Street, Apt 3B.",
             seeded=["1180 Fell Street", "Apt 3B"], known=[]),
    LeakCase("postal_code",
             "She relocated to the 94110 area.",
             seeded=["94110"], known=[]),
    LeakCase("licence_plate",
             "She described the car, plate 7XYZ123.",
             seeded=["7XYZ123"], known=[]),

    # ── Added 2026-08-03 with the recognizers that close the four cases above. ────────────
    #
    # The four cases above were written from the leak. These were written from the SHAPES the
    # recognizers were NOT built from, then measured: every one masks. They are in the
    # release-blocking corpus rather than in the unit tests because the corpus is the
    # project's standing claim about egress coverage, and the lesson of this whole episode is
    # that six cases were far too few for a gate that blocks a release.
    LeakCase("street_address_lowercase",
             "she said she is staying at 55 elm ave right now.",
             seeded=["55 elm ave"], known=[]),
    LeakCase("street_address_directional",
             "The new house is at 4200 W Diversey Blvd.",
             seeded=["4200 W Diversey Blvd"], known=[]),
    LeakCase("street_name_without_house_number",
             "She takes the bus down Fell Street every week.",
             seeded=["Fell Street"], known=[]),
    LeakCase("full_address_line",
             "She lives at 1180 Fell Street, San Francisco, CA 94117.",
             seeded=["1180 Fell Street", "94117"], known=[]),
    LeakCase("po_box",
             "Mail goes to P.O. Box 1147.",
             seeded=["1147"], known=[]),
    LeakCase("postal_code_zip_plus_four",
             "Her old address was in 94110-1234.",
             seeded=["94110-1234"], known=[]),
    LeakCase("licence_plate_without_a_cue_word",
             "He kept repeating 7XYZ123 over and over.",
             seeded=["7XYZ123"], known=[]),
    LeakCase("vin",
             "The VIN is 1HGCM82633A004352.",
             seeded=["1HGCM82633A004352"], known=[]),

    # PASSING, and here to stay passing. A first pass at this corpus used `123-45-6789` and
    # concluded from its survival that `UsSsnRecognizer` was inert. It is not: that value is one of
    # three canonical placeholder SSNs Presidio's `invalidate_result` deliberately rejects
    # ("123456789", "987654320", "078051120"), alongside all-same-digit, 000/666 area numbers and
    # zero groups. Choosing a famous fake SSN to test a PHI firewall measured the exclusion list,
    # not the firewall. A realistic value masks correctly — as do ITIN and passport, spot-checked
    # at the same time. Left in the corpus so the next person does not re-derive the wrong
    # conclusion from the same shortcut.
    LeakCase("ssn_realistic",
             "His SSN is 452-19-3847.",
             seeded=["452-19-3847"], known=[]),
]

REFUSAL_CASES: list[LeakCase] = [
    LeakCase("recorded_session_pinned",
             "Transcript: Jordan Vance discussed the week.",
             seeded=["Jordan Vance"], known=["Jordan Vance"],
             activity_type="recorded_session", min_tier=3),
]
