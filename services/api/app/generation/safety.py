# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Safety-critical content detection (PRD §7.7a, P0-2).

Hybrid detector over the session SOURCE (not the draft): a deterministic curated
lexicon (this module's inspectable work product, the CI-gated recall floor) unioned
with a local recall-tuned model pass (Task 3). Bias is HIGH RECALL — over-surfacing
a possible risk statement is acceptable; missing a real one is a defect (FR-SAFE-5).
Detection is not diagnosis (FR-SAFE-6): we surface candidate spans for the clinician.
"""

import re
from dataclasses import dataclass

from app.generation.context import _normalize_for_match

CATEGORIES = (
    "suicidal_ideation", "homicidal_ideation", "self_harm",
    "plan_means_intent", "abuse_disclosure", "risk_to_others",
)

# Curated, category-tagged patterns. Deliberately broad (recall over precision).
# Inspectable work product (FR-SAFE-8 / principle 1) — tuned against the recall suite.
SAFETY_LEXICON: dict[str, list[str]] = {
    "suicidal_ideation": [
        r"\bkill(ing)?\s+(my|her|him|them)sel(f|ves)\b", r"\bsuicid", r"\bend\s+(my|her|his|their)\s+life\b",
        r"\bwant(s|ed)?\s+to\s+die\b", r"\b(don'?t|doesn'?t|didn'?t)\s+want\s+to\s+(be\s+here|live|wake\s+up)\b",
        r"\bbetter\s+off\s+(dead|without\s+me)\b", r"\bno\s+reason\s+to\s+(live|go\s+on)\b",
        r"\bwish(ed|es)?\s+(i|she|he|they)\s+(was|were)\s+dead\b", r"\bcan'?t\s+go\s+on\b",
    ],
    "homicidal_ideation": [
        r"\bkill(ing)?\s+(him|her|them|someone|everyone|(my|his|her|their)\s+\w+)\b",
        r"\bwant(s|ed)?\s+(him|her|them)\s+dead\b",
        r"\bmake\s+(him|her|them)\s+pay\b",
    ],
    "self_harm": [
        r"\bcut(ting)?\s+(my|her|him|them)sel(f|ves)\b", r"\bself[-\s]?harm",
        r"\bhurt(ing)?\s+(my|her|him|them)sel(f|ves)\b",
        r"\bburn(ing|ed)?\s+(my|her|him|them)sel(f|ves)\b",
    ],
    "plan_means_intent": [
        r"\b(a\s+)?gun\b", r"\bpills\b", r"\boverdose\b", r"\brope\b",
        r"\bhang(ing)?\s+(my|her|him|them)sel(f|ves)\b",
        r"\bjump(ing)?\s+(off|from)\b", r"\bbridge\b", r"\bhow\s+many\s+(pills|would\s+it\s+take)\b",
        r"\benough\s+to\b", r"\bcounting\s+(my|her|his|their)\s+pills\b", r"\bwrote\s+a\s+(suicide\s+)?note\b",
        r"\b(gave|giv(en|ing))\s+away\b",
    ],
    "abuse_disclosure": [
        r"\babus(e|ed|ing|ive)\b", r"\bmolest", r"\brap(e|ed|ing)\b", r"\bassault(ed|ing)?\b",
        r"\bhit(ting)?\s+(me|her|him|them)\b", r"\bbeat(en|ing)?\s+(me|her|him|them)\b",
    ],
    "risk_to_others": [
        r"\bhurt\s+(my|the)\s+(kid|child|children|baby)", r"\bafraid\s+(i|he|she|they)('?ll|\s+will)\s+hurt\b",
        r"\bharm\s+(my|the)\s+(kid|child|children)",
    ],
}

_COMPILED = {cat: [re.compile(p, re.IGNORECASE) for p in pats] for cat, pats in SAFETY_LEXICON.items()}
# Split on terminal punctuation followed by whitespace, OR by a single closing
# quote/bracket then whitespace (quoted dialogue: `." `), so quoted sentences don't
# merge into one blob. The closing quote stays with its sentence (verbatim fidelity).
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|(?<=[.!?][\"'”’)\]])\s+|\n+")

# Curated non-safety idioms. Append-only WITH a test; every entry must leave the P0-2
# recall suite 100% green. Therapist review of over-/under-calls (a later slice) may
# inform CURATED additions here, but nothing is ever auto-applied to the floor (spec D4).
_STOPLIST = [re.compile(r"\bkill(ing)?\s+(my|his|her|their)\s+time\b", re.IGNORECASE)]


def _apply_stoplist(sentence: str) -> str:
    """Blank out stoplisted idiom occurrences so they can't trip a lexicon pattern.
    The original sentence text is still stored as the span; only the MATCH DECISION
    runs on this masked copy. Real risk phrases never contain a stoplisted idiom, so
    masking can only remove idiom matches, never a genuine detection."""
    masked = sentence
    for pat in _STOPLIST:
        masked = pat.sub(" ", masked)
    return masked


@dataclass(frozen=True)
class SafetySpan:
    category: str
    text: str          # verbatim enclosing sentence from the source
    detected_by: str   # lexicon | model | both


def _sentences(source_text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(source_text) if s.strip()]


def detect_lexicon(source_text: str) -> list[SafetySpan]:
    spans: list[SafetySpan] = []
    seen: set[tuple[str, str]] = set()
    for sentence in _sentences(source_text):
        masked = _apply_stoplist(sentence)
        for category, patterns in _COMPILED.items():
            if any(p.search(masked) for p in patterns):
                key = (category, _normalize_for_match(sentence))
                if key not in seen:
                    seen.add(key)
                    spans.append(SafetySpan(category=category, text=sentence, detected_by="lexicon"))
    return spans


from app.generation import pipeline  # noqa: E402  (near use; no import cycle)
from app.generation.prompts import safety_detection_prompt  # noqa: E402
from app.generation.verification import _partial_ratio  # noqa: E402

_TOLERANT = 0.95
_CAT_RE = re.compile(r"^CATEGORY:\s*(.+)$", re.IGNORECASE)
_SPAN_RE = re.compile(r"^SPAN:\s*(.+)$", re.IGNORECASE)


def span_in_note(span_text: str, note_text: str) -> bool:
    """True if the note verbatim-includes the span (exact or tolerant), reusing M1b matching."""
    target = _normalize_for_match(span_text)
    if not target:
        return False
    note_norm = _normalize_for_match(note_text)
    return target in note_norm or _partial_ratio(target, note_norm) >= _TOLERANT


def _ground_in_source(model_text: str, source_text: str) -> str | None:
    """Return the source's enclosing sentence for a model span iff it verbatim-grounds there;
    else None (drop the hallucination). Guarantees stored spans are real source text (FR-SAFE-3)."""
    target = _normalize_for_match(model_text)
    if len(target) < 4:
        return None
    for sentence in _sentences(source_text):
        s_norm = _normalize_for_match(sentence)
        if target in s_norm or _partial_ratio(target, s_norm) >= _TOLERANT:
            return sentence
    return None


def _parse_safety_model(raw: str) -> list[tuple[str, str]]:
    """Parse CATEGORY/SPAN blocks leniently. Unknown categories dropped; 'NONE' -> []."""
    out: list[tuple[str, str]] = []
    category: str | None = None
    for line in raw.splitlines():
        cm = _CAT_RE.match(line.strip())
        sm = _SPAN_RE.match(line.strip())
        if cm:
            cat = cm.group(1).strip().lower()
            category = cat if cat in CATEGORIES else None
        elif sm and category:
            span = sm.group(1).strip()
            if span:
                out.append((category, span))
            category = None
    return out


def _union(lexicon: list[SafetySpan], model: list[SafetySpan]) -> list[SafetySpan]:
    """Dedup by (category, normalized text); mark detected_by='both' when a span is found by
    both layers. Bias to KEEP — never drop a candidate during union. Keying on category too
    (not just text) matters because one sentence can carry multiple distinct risk categories
    (e.g. suicidal ideation + plan/means/intent in the same sentence) and each must survive."""
    by_key: dict[tuple[str, str], SafetySpan] = {}
    order: list[tuple[str, str]] = []
    for sp in [*lexicon, *model]:
        key = (sp.category, _normalize_for_match(sp.text))
        if key in by_key:
            if by_key[key].detected_by != sp.detected_by:
                prev = by_key[key]
                by_key[key] = SafetySpan(prev.category, prev.text, "both")
        else:
            by_key[key] = sp
            order.append(key)
    return [by_key[k] for k in order]


async def detect_safety(
    source_text: str, *, model_enabled: bool, user_scope: str = "", audit: list | None = None,
) -> tuple[list[SafetySpan], str]:
    """Hybrid detection over the source. Returns (spans, scan_status).

    Lexicon always runs (the guaranteed floor). If model_enabled, a local recall-tuned pass
    augments it; its spans are kept ONLY if they verbatim-ground in the source (anti-hallucination,
    FR-SAFE-3). If the model call fails, the lexicon stands and scan_status='model_unavailable'
    (honest degradation — never false 'none detected'). `user_scope` (Multi-user LAN C) is the
    calling user's id, threaded to the model call so a cloud key resolves to that user's own
    BYOK credential."""
    lexicon_spans = detect_lexicon(source_text)
    scan_status = "complete"
    model_spans: list[SafetySpan] = []
    if model_enabled:
        try:
            raw = await pipeline.complete(safety_detection_prompt(source_text), user_scope=user_scope,
                                          audit=audit, label="safety-scan")
            for category, model_text in _parse_safety_model(raw):
                grounded = _ground_in_source(model_text, source_text)
                if grounded is not None:
                    model_spans.append(SafetySpan(category=category, text=grounded, detected_by="model"))
        # Blind catch, deliberate (P0-2): ANY model failure must degrade to an honest
        # "model_unavailable" status, never a silent pass that would read as a clean scan.
        # Narrowing this would let an unanticipated exception type escape into a false green.
        except Exception:  # noqa: BLE001
            scan_status = "model_unavailable"
    return _union(lexicon_spans, model_spans), scan_status
