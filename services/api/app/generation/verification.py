# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Verified-quotation cascade (PRD §7.5a, ADR-0005).

Verifies each attributed span against a per-client source corpus:
  Stage 1 exact substring  -> deterministic, free
  Stage 2 tolerant fuzzy    -> deterministic, free (stdlib difflib, no new dep)
  Stage 3 grounding judge    -> optional, local-only, fallback (see Task 4)

Source order is session-first (the current clinician input is the trusted source
for this session, FR-VQ-3) then the client's record (prior signed notes + profile).
Per-client isolation: `sources` is always built from a single client's rows.
"""

from dataclasses import dataclass
from difflib import SequenceMatcher

from app.generation.attribution import AttributedSpan
from app.generation.context import _normalize_for_match
from app.generation.targets import GenerationTarget

_TOLERANT_THRESHOLD = 0.95
_MIN_TARGET_LEN = 3  # normalized chars; shorter is too weak to verify meaningfully

# Same field/label set the client-context builder uses (kept in sync deliberately).
_PROFILE_FIELDS = [
    ("presenting_concerns", "Presenting concerns"), ("relevant_history", "Relevant history"),
    ("presenting_symptoms", "Presenting symptoms"), ("insurance_diagnosis", "Diagnosis (ICD-10)"),
    ("strengths", "Strengths"), ("obstacles", "Obstacles"),
    ("long_term_goals", "Long-term goals"), ("short_term_goals", "Short-term goals"),
    ("cultural_factors", "Cultural factors"), ("risk_assessment", "Standing risk assessment"),
    ("additional_notes", "Additional notes"),
]


@dataclass(frozen=True)
class SourceDoc:
    label: str
    text: str


@dataclass(frozen=True)
class VerificationResult:
    claim_text: str
    source_ref: str | None
    stage: str       # exact | tolerant | judge
    result: str      # verified | unverified | partial
    confidence: str | None


def build_client_record(client: dict, prior_activities: list[dict]) -> list[SourceDoc]:
    """The client's persisted record: prior signed/amended notes + non-empty profile fields.

    Does NOT include the current session input — the caller prepends that as the
    trusted 'This session' source.
    """
    docs: list[SourceDoc] = []
    for act in prior_activities:  # newest first
        text = (act.get("final_content") or "").strip()
        if text:
            date = (act.get("date") or "").strip()
            docs.append(SourceDoc(label=f"Prior note {date}".strip(), text=text))
    for key, label in _PROFILE_FIELDS:
        val = (client.get(key) or "").strip()
        if val:
            docs.append(SourceDoc(label=f"Profile: {label}", text=val))
    return docs


def _partial_ratio(target: str, source: str) -> float:
    """Best alignment of `target` as a substring-window of `source` (classic partial ratio).

    Avoids the scatter false-positives of a whole-string subsequence match: only a
    contiguous window of source the size of target is compared. Inputs are already
    normalized; sizes are note/record-scale (KB), so the O(n*m) sweep is fine.
    """
    if not target or not source:
        return 0.0
    if target in source:
        return 1.0
    if len(target) >= len(source):
        return SequenceMatcher(None, target, source).ratio()
    best = 0.0
    for i in range(len(source) - len(target) + 1):
        window = source[i:i + len(target)]
        best = max(best, SequenceMatcher(None, target, window).ratio())
        if best == 1.0:
            break
    return best


def verify_deterministic(span: AttributedSpan, sources: list[SourceDoc]) -> VerificationResult | None:
    """Stages 1-2. Returns a verified result, or None when unresolved (Task-4 judge decides)."""
    target = _normalize_for_match(span.target_text)
    if len(target) < _MIN_TARGET_LEN:
        return None
    # Stage 1 — exact substring (session sources are ordered first by the caller)
    for src in sources:
        if target in _normalize_for_match(src.text):
            return VerificationResult(span.target_text, src.label, "exact", "verified", "1.00")
    # Stage 2 — tolerant fuzzy
    best_label, best_score = None, 0.0
    for src in sources:
        score = _partial_ratio(target, _normalize_for_match(src.text))
        if score > best_score:
            best_label, best_score = src.label, score
    if best_score >= _TOLERANT_THRESHOLD:
        return VerificationResult(span.target_text, best_label, "tolerant", "verified", f"{best_score:.2f}")
    return None


def pill_state(results) -> str:
    """ADR-0005 four-state gate over anything exposing `.result`. Grey is a zero count."""
    results = list(results)
    if not results:
        return "grey"
    if any(r.result == "unverified" for r in results):
        return "red"
    if any(r.result == "partial" for r in results):
        return "yellow"
    return "green"


from app.generation import pipeline  # noqa: E402  (kept near use; no import cycle)
from app.generation.prompts import grounding_judge_prompt  # noqa: E402


def _parse_judge(raw: str) -> tuple[str, str | None]:
    """Parse the strict judge format. Unparseable -> ('no', None) (honest: unverified)."""
    verdict, conf = "no", None
    for line in raw.splitlines():
        low = line.strip().lower()
        if low.startswith("verdict:"):
            v = low.split(":", 1)[1].strip()
            if v in ("yes", "partial", "no"):
                verdict = v
        elif low.startswith("confidence:"):
            c = low.split(":", 1)[1].strip()
            if c in ("high", "medium", "low"):
                conf = c
    return verdict, conf


async def _run_judge(
    span: AttributedSpan, sources: list[SourceDoc], target: GenerationTarget | None = None,
    user_scope: str = "", audit: list | None = None,
) -> VerificationResult:
    sources_text = "\n\n".join(f"[{s.label}]\n{s.text}" for s in sources)
    try:
        raw = await pipeline.complete(
            grounding_judge_prompt(span.target_text, sources_text), target, user_scope=user_scope,
            audit=audit, label="verification-judge",
        )
    # Blind catch, deliberate (P0-1): as in safety.py -- any judge failure must return "unverified",
    # and a narrower catch risks an unhandled type bypassing that honest degradation.
    except Exception:  # noqa: BLE001
        # Judge unavailable -> honest degradation, never false-green.
        return VerificationResult(span.target_text, None, "judge", "unverified", None)
    verdict, conf = _parse_judge(raw)
    result = {"yes": "verified", "partial": "partial", "no": "unverified"}[verdict]
    ref = "Grounding judge" if result != "unverified" else None
    return VerificationResult(span.target_text, ref, "judge", result, conf)


async def verify_spans(
    spans: list[AttributedSpan], sources: list[SourceDoc], *,
    judge_enabled: bool, target: GenerationTarget | None = None, user_scope: str = "",
    audit: list | None = None,
) -> list[VerificationResult]:
    """Verify every span: deterministic Stages 1-2 first, Stage-3 judge only on the unresolved.

    `target` (omitted -> today's local judge call, unchanged) is threaded to the judge's
    `pipeline.complete` call only — the judge prompt is PHI-bearing (it embeds the source
    corpus text), so it must be firewalled the same way as every other cloud-bound call.
    `user_scope` (Multi-user LAN C) is the calling user's id, threaded to the same call so
    a cloud key resolves to that user's own BYOK credential, not another user's.
    """
    results: list[VerificationResult] = []
    for span in spans:
        det = verify_deterministic(span, sources)
        if det is not None:
            results.append(det)
        elif judge_enabled:
            results.append(await _run_judge(span, sources, target, user_scope=user_scope, audit=audit))
        else:
            # Deterministic failed and judge is off -> unverified via the last stage run.
            results.append(VerificationResult(span.target_text, None, "tolerant", "unverified", None))
    return results
