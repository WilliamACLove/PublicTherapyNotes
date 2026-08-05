# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import re

from app.generation.formats import FORMATS

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_PROFILE_FIELDS = [
    ("presenting_concerns", "Presenting concerns"), ("relevant_history", "Relevant history"),
    ("presenting_symptoms", "Presenting symptoms"), ("insurance_diagnosis", "Diagnosis (ICD-10)"),
    ("strengths", "Strengths"), ("obstacles", "Obstacles"),
    ("long_term_goals", "Long-term goals"), ("short_term_goals", "Short-term goals"),
    ("cultural_factors", "Cultural factors"), ("risk_assessment", "Standing risk assessment"),
    ("additional_notes", "Additional notes"),
]


def build_client_context(client: dict) -> str:
    lines = []
    for key, label in _PROFILE_FIELDS:
        val = (client.get(key) or "").strip()
        if val:
            lines.append(f"{label}: {val}")
    return "\n".join(lines) if lines else "(no additional client context on file)"


def strip_think(text: str) -> str:
    return _THINK.sub("", text)


def _is_heading(sentence: str, format_id: str) -> bool:
    fmt = FORMATS[format_id]
    s = sentence.strip().strip("*").strip()
    return any(s.lower() == sec.lower() for sec in fmt.sections)


_QUOTE_STRIP = str.maketrans("", "", "\u0022\u201c\u201d\u0027\u2018\u2019")


def _normalize_for_match(text: str) -> str:
    # Drop quotation marks (notes often lift client quotes into "scare quotes")
    # and trailing sentence punctuation so verbatim substring checks aren't
    # defeated by cosmetic differences between the note and the raw input.
    cleaned = text.translate(_QUOTE_STRIP)
    cleaned = " ".join(cleaned.split()).lower()
    return cleaned.rstrip(".,!?;:")


def provenance_map(note_text: str, user_input: str, format_id: str) -> list[dict]:
    user_norm = _normalize_for_match(user_input)
    user_sentences = [
        _normalize_for_match(s)
        for s in re.split(r"(?<=[.!?])\s+|\n+", user_input)
        if s.strip()
    ]
    segments: list[dict] = []
    for raw in re.split(r"(?<=[.!?])\s+|\n+", note_text):
        seg = raw.strip()
        if not seg:
            continue
        if _is_heading(seg, format_id):
            kind = "deterministic"
        else:
            seg_norm = _normalize_for_match(seg.strip("*"))
            is_verbatim = len(seg.split()) >= 3 and (
                seg_norm in user_norm
                or any(us in seg_norm for us in user_sentences if len(us.split()) >= 3)
            )
            kind = "verbatim" if is_verbatim else "model"
        segments.append({"text": seg, "kind": kind})
    return segments
