# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Geography and vehicle recognizers — the classes Presidio does not ship (2026-08-03).

WHY. Presidio's predefined set covers names, contact details and the number-shaped US
identifiers (US_SSN, US_ITIN, US_PASSPORT all fire correctly on realistic values). It
ships NOTHING for street addresses, postal codes or vehicle identifiers, and spaCy NER
tags a *city* as LOCATION while walking straight past the street line above it. Measured
in the running gateway on 2026-08-03: `She was evicted from 42 Oak Street last month.`
masked only `last month`, and `He moved to 1180 Fell Street, Apt 3B.` was untouched
end to end. Street address is HIPAA identifier #1; vehicle identifiers are #12.

POSTURE. Masking here is REVERSIBLE -- the reverse map restores every placeholder in the
response -- so an over-mask costs the model a little context, while an under-mask puts a
real identifier in front of a third party. The patterns are therefore tuned to recall,
with precision defended by an explicit benign corpus in
`tests/test_geo_vehicle_recognizers.py` rather than by timid regexes. Every deliberate
over-mask is named in a comment where it lives.

BOUNDS -- MEASURED, not guessed, and stated so nobody reads this file as a completeness
claim. Sixteen adversarial cases these patterns were NOT written from: twelve masked on
the first cut, fourteen after the maintainer chose the locative-cue rule. The two that
still leak:

    "The shelter is on 16th and Mission."             -> leaks (an intersection: no house
                                                         number and no street-type suffix,
                                                         so nothing here can key on it)
    "Her mother's house at 9 Rue de la Paix came up." -> leaks (non-US format, and a
                                                         single-digit house number, which
                                                         the locative rule excludes on
                                                         purpose -- see _SUFFIXLESS_VALUE)

Two further known bounds: a unit designated by a bare letter ("Apt B") is not matched, and
a personalised plate with fewer than three digits ("HEALR7") is masked only incidentally,
by spaCy reading it as a name -- not by any rule here.

This module reduces the recall gap in these classes. It does not close them, and no
NER/regex system can promise that it has."""

import re
from collections.abc import Callable

from presidio_analyzer import EntityRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpArtifacts


class _Rule:
    """One regex, its score, and an optional post-match validator.

    Span groups: when the pattern defines groups named `v`, `v2`, ... only those groups
    are reported. Presidio's own PatternRecognizer always spans `match.span(0)`, which
    would make a context-cued pattern ("plate 7XYZ123") mask the cue word along with the
    value -- costing the model the fact that a vehicle was discussed at all. More than one
    value group exists because one sentence can name two addresses ("moved from A to B")."""

    def __init__(self, name: str, regex: str, score: float,
                 flags: int = 0, validator: Callable[[str], bool] | None = None):
        self.name = name
        self.compiled = re.compile(regex, flags)
        self.score = score
        self.validator = validator
        named = sorted(g for g in self.compiled.groupindex if g.startswith("v"))
        self.span_groups: list[str | int] = list(named) if named else [0]


class RegexRecognizer(EntityRecognizer):
    """A deterministic regex recognizer with capture-group spans and validators."""

    def __init__(self, supported_entity: str, rules: list[_Rule], name: str):
        self._rules = rules
        super().__init__(supported_entities=[supported_entity], name=name, supported_language="en")

    def load(self) -> None:  # required by EntityRecognizer; nothing to load
        pass

    def analyze(self, text: str, entities: list[str],
                nlp_artifacts: NlpArtifacts | None = None) -> list[RecognizerResult]:
        entity = self.supported_entities[0]
        if entities and entity not in entities:
            return []
        results: list[RecognizerResult] = []
        for rule in self._rules:
            for match in rule.compiled.finditer(text):
                for group in rule.span_groups:
                    start, end = match.span(group)
                    if start < 0 or start == end:   # optional group that did not participate
                        continue
                    if rule.validator is not None and not rule.validator(text[start:end]):
                        continue
                    results.append(RecognizerResult(
                        entity_type=entity, start=start, end=end, score=rule.score,
                    ))
        return results


# ── street addresses ────────────────────────────────────────────────────────────────

# Street-type suffixes, abbreviated and spelled out. Matched case-insensitively, because
# a therapist typing fast writes "55 elm ave".
_SUFFIX = (r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct"
           r"|Place|Pl|Terrace|Ter|Circle|Cir|Way|Parkway|Pkwy|Highway|Hwy|Route|Rte"
           r"|Trail|Trl|Square|Sq|Loop|Alley|Crescent|Close|Mews|Row)")

# A street NAME word. The stop-word veto is what keeps ordinary prose intact: without it
# "she lives 2 blocks from Main St" matches from the "2" and eats "blocks from".
_STOP = (r"(?:from|to|the|and|of|in|at|on|for|with|about|into|per|by|a|an|is|was|were"
         r"|her|his|my|our|their|that|this)")
_NAME_WORD = rf"(?!{_STOP}\b)[A-Za-z0-9'’.\-]+"

_DIRECTIONAL = r"(?:[NSEW]\.?|NE|NW|SE|SW|North|South|East|West)"

# A unit designator hanging off the end of an address: ", Apt 3B", " #12", " Suite 210".
# The value must contain a DIGIT -- that is what stops "unit of alcohol" from matching.
_TRAILING_UNIT = (r"(?:\s*,?\s*(?:Apt|Apartment|Unit|Ste|Suite|Rm|Room|Fl|Floor|Bldg|Building|#)"
                  r"\.?\s*#?\s*[A-Za-z0-9\-]*\d[A-Za-z0-9\-]*)?")

# House number, optional directional, ONE TO THREE name words, then a suffix.
# The `{1,3}` lower bound of 1 is load-bearing: every real US street address has a name
# between the number and the suffix, and allowing zero turns "a 3 way call" and
# "she saw 2 Dr Reyes" into addresses.
_NUMBERED_ADDRESS = (rf"\b\d{{1,6}}(?:-\d{{1,4}})?[A-Za-z]?\s+(?:{_DIRECTIONAL}\s+)?"
                     rf"(?:{_NAME_WORD}\s+){{1,3}}{_SUFFIX}\b\.?{_TRAILING_UNIT}")

# A street name with NO house number ("down Fell Street"). Case-SENSITIVE and restricted
# to unambiguous suffixes on purpose: a case-insensitive version of this, or one that
# accepted Way/Court/Place/Drive, masks "a 3 way call", "a Family Court hearing" and
# "she would Drive herself".
_BARE_SUFFIX = r"(?:Street|Avenue|Ave|Boulevard|Blvd|Road|Rd|Lane|Ln|Highway|Hwy|Parkway|Pkwy|St)"
_BARE_STREET = rf"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){{0,2}}\s+{_BARE_SUFFIX}\b\.?"

_PO_BOX = r"\bP\.?\s?O\.?\s*Box\s*#?\s*\d{1,7}\b"

# A unit designator standing alone, when the street line is on another line or absent.
_STANDALONE_UNIT = r"\b(?:Apt|Apartment|Unit|Ste|Suite)\.?\s*#?\s*[A-Za-z0-9\-]*\d[A-Za-z0-9\-]*\b"

# An address whose street name carries NO suffix -- "2200 Broadway", "55 Divisadero" -- which
# the patterns above cannot see, because the suffix is what they key on. Matching
# `number + Capitalised word` unconditionally would mask "she took 2 Advil" and "she saw
# 2 Dr Reyes" on every note, so a LOCATIVE CUE is required: an address follows "lives at" /
# "moved to" / "the address is"; a medication dose does not. `v2` exists because one sentence
# routinely names two homes -- "she moved from 1180 Fell to 55 Divisadero" -- and masking only
# the first would read as though the firewall had handled the sentence.
_LOCATIVE_CUE = (r"(?:lives?|lived|living|resides?|stays?|staying|moved|relocated|evicted"
                 r"|address(?:\s+is|\s+as|\s+was)?)"
                 r"(?:\s+(?:at|to|from|in|into|out\s+of|is|as|was))?")
# TWO OR MORE digits, and that lower bound is load-bearing. With `\d{1,6}` the cue alone was
# not enough: "he moved from 2 Klonopin daily down to 1", "she stays at 2 Advil when the
# headaches start" and "she moved out of 2 Bedroom shares" all matched -- medication titration
# is exactly the prose this rule was supposed to leave alone. Every suffix-less address worth
# catching carries a multi-digit house number (2200 Broadway, 55 Divisadero, 88 Guerrero); a
# tablet count is one digit. A genuine single-digit suffix-less address is the accepted cost,
# and the common single-digit cases carry a suffix anyway ("1 Infinite Loop"), so the
# suffix patterns above already hold them.
_SUFFIXLESS_VALUE = r"\d{2,6}(?:-\d{1,4})?[A-Za-z]?\s+[A-Z][A-Za-z'’\-]+(?:\s+[A-Z][A-Za-z'’\-]+){0,2}"
_CUED_SUFFIXLESS_ADDRESS = (rf"(?i:{_LOCATIVE_CUE})\s+(?P<v>{_SUFFIXLESS_VALUE})"
                            rf"(?:\s+to\s+(?P<v2>{_SUFFIXLESS_VALUE}))?")

STREET_ADDRESS_RULES = [
    _Rule("numbered_address", _NUMBERED_ADDRESS, 0.9, re.IGNORECASE),
    _Rule("cued_suffixless_address", _CUED_SUFFIXLESS_ADDRESS, 0.9),
    _Rule("bare_street_name", _BARE_STREET, 0.9),
    _Rule("po_box", _PO_BOX, 0.9, re.IGNORECASE),
    _Rule("standalone_unit", _STANDALONE_UNIT, 0.9, re.IGNORECASE),
]


# ── postal codes ────────────────────────────────────────────────────────────────────

# DELIBERATE over-mask: any standalone five-digit number is treated as a ZIP. Requiring a
# city/state cue would miss "she moved to 94110", which is the exact shape that leaked.
# The cost lands on bare five-digit numbers like a claim number -- itself an identifier.
POSTAL_CODE_RULES = [
    _Rule("us_zip", r"\b\d{5}(?:-\d{4})?\b", 0.85),
]


# ── vehicle identifiers ─────────────────────────────────────────────────────────────

def _has_digit(value: str) -> bool:
    return any(c.isdigit() for c in value)


def _plate_shaped(value: str) -> bool:
    """An uncued token only counts as a plate if it mixes letters with THREE or more
    digits. Two digits would swallow "COVID19" and "ICD10"; three does not, and still
    matches every common US plate format (7XYZ123, 8ZKD991, ABC1234)."""
    return any(c.isalpha() for c in value) and sum(c.isdigit() for c in value) >= 3


# The cue is case-insensitive; the VALUE is not. Uppercase-only values keep the filler
# words out of the span ("the plate was ABC 1234" must not mask "was").
_CUED_PLATE = (r"(?i:(?:licen[cs]e\s+plates?|plates?|tags?|registration))"
               r"(?i:(?:\s+(?:number|no|was|is|reads?))?)\s*[:#]?\s*"
               r"(?P<v>[A-Z0-9][A-Z0-9\-]{2,7}(?:[ \-][A-Z0-9]{1,7})?)")

_UNCUED_PLATE = r"\b[A-Z0-9]{5,8}\b"

# 17 characters, no I/O/Q by standard. Distinctive enough to need no cue.
_VIN = r"\b[A-HJ-NPR-Z0-9]{17}\b"

VEHICLE_ID_RULES = [
    _Rule("cued_plate", _CUED_PLATE, 0.85, validator=_has_digit),
    _Rule("uncued_plate", _UNCUED_PLATE, 0.85, validator=_plate_shaped),
    _Rule("vin", _VIN, 0.9),
]


def build_geo_vehicle_recognizers() -> list[RegexRecognizer]:
    """The recognizers registered alongside Presidio's predefined set."""
    return [
        RegexRecognizer("STREET_ADDRESS", STREET_ADDRESS_RULES, name="StreetAddressRecognizer"),
        RegexRecognizer("POSTAL_CODE", POSTAL_CODE_RULES, name="PostalCodeRecognizer"),
        RegexRecognizer("VEHICLE_ID", VEHICLE_ID_RULES, name="VehicleIdRecognizer"),
    ]
