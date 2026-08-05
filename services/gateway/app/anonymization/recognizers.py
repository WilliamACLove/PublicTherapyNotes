# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Presidio analyzer + recognizers for the anonymization firewall (M1.1a).

Three detection layers:
  - Presidio built-ins (spaCy NER + regex): PERSON, DATE_TIME, PHONE_NUMBER,
    EMAIL_ADDRESS, LOCATION, US_SSN, plus a custom DOB regex.
  - Our own geography/vehicle recognizers (`geo_vehicle.py`): STREET_ADDRESS,
    POSTAL_CODE, VEHICLE_ID. Presidio ships no recognizer for these classes and
    spaCy tags a city while walking past the street line, so they egressed
    verbatim until 2026-08-03. See that module for the measurements.
  - A per-request KnownClientEntityRecognizer (CLIENT_KNOWN) matching the
    structured identity values the app already holds (name, DOB, identifier)
    at max confidence -- the guaranteed floor. Incidental/third-party PHI is
    the NER sweep's job, not this recognizer's.

Do not read a recognizer's registration as proof of its behaviour, in either
direction. The predefined US_SSN recognizer was called inert here on the strength of
`123-45-6789` surviving -- which is one of three canonical placeholder SSNs Presidio's
`invalidate_result` rejects on purpose. Measure against the real analyzer, and read
`invalidate_result` with `inspect.getsource` before believing a negative result."""

import re

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
from presidio_analyzer.nlp_engine import NlpEngineProvider

from app.anonymization.geo_vehicle import build_geo_vehicle_recognizers
from app.config import settings

_DOB_RECOGNIZER = PatternRecognizer(
    supported_entity="DOB",
    patterns=[
        Pattern(name="dob_numeric", regex=r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", score=0.85),
    ],
)

_analyzer: AnalyzerEngine | None = None


def get_analyzer() -> AnalyzerEngine:
    """Lazily build and cache the analyzer (loads the spaCy model once)."""
    global _analyzer
    if _analyzer is None:
        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": settings.spacy_model}],
        })
        registry = RecognizerRegistry()
        registry.load_predefined_recognizers()
        registry.add_recognizer(_DOB_RECOGNIZER)
        for recognizer in build_geo_vehicle_recognizers():
            registry.add_recognizer(recognizer)
        _analyzer = AnalyzerEngine(nlp_engine=provider.create_engine(), registry=registry)
    return _analyzer


def build_known_entity_recognizer(known_entities: list[str]) -> PatternRecognizer | None:
    """A deterministic recognizer that matches the exact known identity values at
    max score. Longer values first so multi-word names win over their substrings.
    Returns None when there is nothing to match."""
    cleaned = sorted({e.strip() for e in known_entities if e and e.strip()}, key=lambda v: (-len(v), v))
    if not cleaned:
        return None
    patterns = [
        Pattern(name=f"known_{i}", regex=re.escape(value), score=1.0)
        for i, value in enumerate(cleaned)
    ]
    return PatternRecognizer(supported_entity="CLIENT_KNOWN", patterns=patterns)
