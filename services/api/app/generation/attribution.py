# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Deterministic attribution detection (FR-VQ-4, inspectable work product).

Finds the spans a generated note frames as *something the client said, reported,
or did* — the units the verified-quotation cascade must check. Two kinds:
  - "quote": text in double/curly quotation marks (the client's words).
  - "cue_verb": a client referent + a *reporting* verb + the reported clause.

The reporting-verb list is deliberately narrow: only verbs where the client is
the *source of information*. Clinician-observation verbs (appeared/seemed/...) are
excluded — they are the therapist's own judgment, not an attributed client claim,
and including them is the main false-positive risk (PRD §10.4). The model never
self-tags attributions; it appears only at the cascade's Stage-3 fallback.
"""

import re
from dataclasses import dataclass

REPORTING_VERBS = [
    "complained of", "reported", "reports", "stated", "states", "said", "says",
    "denied", "denies", "endorsed", "endorses", "described", "describes",
    "disclosed", "shared", "expressed", "indicated", "indicates",
    "acknowledged", "admitted",
]
# NOT reporting verbs — clinician observation/judgment. Documented, not matched.
OBSERVATION_VERBS = ["appeared", "seemed", "presented", "exhibited", "displayed", "was"]

_REFERENT = r"(?:the\s+)?(?:client|patient|they|she|he)"
# longest-first so "complained of" wins over any shorter overlap
_VERB_ALT = "|".join(re.escape(v) for v in sorted(REPORTING_VERBS, key=len, reverse=True))
_CUE_RE = re.compile(
    rf"\b(?P<ref>{_REFERENT})\s+(?P<verb>{_VERB_ALT})\b[\s:,-]*(?P<obj>[^.!?\n]+)",
    re.IGNORECASE,
)
# Match straight and curly quotes; require content 3+ chars excluding all quote types
_STRAIGHT_QUOTE = chr(0x0022)  # U+0022
_LEFT_CURLY = chr(0x201C)      # U+201C
_RIGHT_CURLY = chr(0x201D)     # U+201D
_ALL_QUOTES = _STRAIGHT_QUOTE + _LEFT_CURLY + _RIGHT_CURLY
_QUOTE_RE = re.compile(f'[{_ALL_QUOTES}]([^{_ALL_QUOTES}]{{3,}})[{_ALL_QUOTES}]')
# Strip quote characters (straight + curly double) from cue-verb objects so a
# quote followed by trailing words in the same clause doesn't produce a
# garbled duplicate cue_verb span. Apostrophes are NOT in this table —
# "client's" must stay readable in target_text.
_QUOTE_TABLE = str.maketrans("", "", "\"“”")


@dataclass(frozen=True)
class AttributedSpan:
    text: str            # full detected span (for display/inline marking)
    kind: str            # "quote" | "cue_verb"
    target_text: str     # the content to verify
    cue: str | None = None


def detect_attributions(note_text: str) -> list[AttributedSpan]:
    spans: list[AttributedSpan] = []
    quote_targets: set[str] = set()
    quote_content_spans: list[tuple[int, int]] = []

    for m in _QUOTE_RE.finditer(note_text):
        content = m.group(1).strip()
        if not content:
            continue
        # Record every quote's content position, even duplicate text — this
        # drives the positional cue dedup below, which is independent of the
        # (text-based) dedup of the emitted quote spans themselves.
        quote_content_spans.append((m.start(1), m.end(1)))
        low = content.lower()
        if low in quote_targets:
            continue
        quote_targets.add(low)
        spans.append(AttributedSpan(text=m.group(0), kind="quote", target_text=content))

    seen_cues: set[str] = set()
    for m in _CUE_RE.finditer(note_text):
        obj = m.group("obj")
        stripped = " ".join(obj.translate(_QUOTE_TABLE).split()).strip()
        low = stripped.lower()
        o_start, o_end = m.span("obj")
        # Skip only when a quote's content physically lies within this cue's
        # own object region (e.g. `said "X" this week` — the quote span alone
        # covers X). A quote elsewhere in the note must NOT suppress an
        # unrelated cue clause that happens to share a substring (e.g. a
        # "tired" quote must not swallow a later "increasing tiredness" cue).
        quote_inside_obj = any(o_start <= qs and qe <= o_end for (qs, qe) in quote_content_spans)
        if not stripped or low in seen_cues or quote_inside_obj:
            continue
        seen_cues.add(low)
        spans.append(AttributedSpan(
            text=m.group(0).strip(), kind="cue_verb",
            target_text=stripped, cue=m.group("verb").lower(),
        ))
    return spans
