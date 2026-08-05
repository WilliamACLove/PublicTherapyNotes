# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Reversible scrub + verification re-scan + streaming rehydration (M1.1a).

scrub(): detect -> substitute each entity with a stable, coherent placeholder
  ([TYPE_n], reused per identical original) -> build reverse_map. The map is held
  in memory for the request only; never persisted, logged, or sent.
verify_clean(): the fail-closed heart -- re-scan the masked text; any surviving
  identifier -> the caller must refuse egress.
rehydrate(): map placeholders back to originals in a streamed response, buffering
  a trailing partial placeholder split across chunk boundaries."""

from collections.abc import AsyncIterator, Iterable, Iterator
from dataclasses import dataclass

from presidio_analyzer import RecognizerResult

from app.anonymization.recognizers import build_known_entity_recognizer, get_analyzer


@dataclass
class ScrubResult:
    masked_text: str
    reverse_map: dict[str, str]      # placeholder -> original
    entity_counts: dict[str, int]    # entity_type -> count of distinct originals


@dataclass
class _Span:
    start: int
    end: int
    entity_type: str
    score: float


def _merge_overlapping(results: list[RecognizerResult]) -> list[_Span]:
    """Merge overlapping detected spans into union spans so no flagged character is
    ever left unmasked (fail-closed: overlap resolution must never SHRINK coverage).
    The union takes the highest-score contributing entity type as its placeholder type.

    `entity_type` is part of the sort key ONLY as a tie-break. Two recognizers can claim
    the identical span at the identical score (DateRecognizer and PostalCodeRecognizer both
    claim a bare 5-digit number), and Presidio returns tied results in a different order
    from process to process -- which made the placeholder type, and so the audit record
    shown to the therapist, nondeterministic. It never affected masking or the count."""
    spans = sorted(results, key=lambda r: (r.start, -(r.end), r.entity_type))
    merged: list[_Span] = []
    for r in spans:
        if merged and r.start < merged[-1].end:      # strict overlap
            m = merged[-1]
            m.end = max(m.end, r.end)
            if r.score > m.score:
                m.entity_type = r.entity_type
                m.score = r.score
        else:
            merged.append(_Span(r.start, r.end, r.entity_type, r.score))
    return merged


def scrub(text: str, known_entities: list[str]) -> ScrubResult:
    analyzer = get_analyzer()
    ad_hoc = []
    known = build_known_entity_recognizer(known_entities)
    if known is not None:
        ad_hoc.append(known)
    results = analyzer.analyze(text=text, language="en", ad_hoc_recognizers=ad_hoc)
    spans = _merge_overlapping(results)

    placeholder_for_original: dict[str, str] = {}
    reverse_map: dict[str, str] = {}
    entity_counts: dict[str, int] = {}
    type_counters: dict[str, int] = {}
    for r in sorted(spans, key=lambda r: r.start):
        original = text[r.start:r.end]
        if original not in placeholder_for_original:
            n = type_counters.get(r.entity_type, 0) + 1
            type_counters[r.entity_type] = n
            ph = f"[{r.entity_type}_{n}]"
            placeholder_for_original[original] = ph
            reverse_map[ph] = original
            entity_counts[r.entity_type] = entity_counts.get(r.entity_type, 0) + 1

    masked = text
    for r in sorted(spans, key=lambda r: r.start, reverse=True):
        original = text[r.start:r.end]
        ph = placeholder_for_original[original]
        masked = masked[:r.start] + ph + masked[r.end:]

    return ScrubResult(masked_text=masked, reverse_map=reverse_map, entity_counts=entity_counts)


# Lowercase, non-entity-like token used to neutralize our own placeholders before the
# verify_clean re-scan. MUST stay lowercase (see the note in verify_clean): a capitalized
# token is read by Presidio as a name initial at a sentence boundary.
_PLACEHOLDER_NEUTRAL = "redacted"


def verify_clean(masked_text: str, placeholders: set[str], known_entities: list[str] | None = None) -> bool:
    """Re-scan the masked text; return True ONLY if no identifier survives.

    Fail-closed net for the egress path. NOTE on bounds: this catches residuals that the
    built-in Presidio recognizers OR the known-entity recognizer can detect. An identifier
    that NO recognizer produces a span for (a true detection-recall miss) is bounded by
    detection recall, not by this net -- verify_clean cannot see what was never detected.
    Our own placeholders are neutralized first so they are not mistaken for residual PHI."""
    probe = masked_text
    for ph in placeholders:
        # Neutralize OUR placeholders before the re-scan. The replacement MUST be a
        # lowercase, non-entity-like token: the previous "X" was read by Presidio as a
        # PERSON initial at a sentence boundary ("... X."), synthesizing a PHANTOM residual
        # and falsely refusing egress on essentially any note ending in a masked entity
        # (found by the M1.1b-2 on-hardware cloud round-trip). A lowercase word carries no
        # NER signal and preserves word boundaries (avoids merging neighbours into a span).
        probe = probe.replace(ph, _PLACEHOLDER_NEUTRAL)
    ad_hoc = []
    known = build_known_entity_recognizer(known_entities or [])
    if known is not None:
        ad_hoc.append(known)
    results = get_analyzer().analyze(text=probe, language="en", ad_hoc_recognizers=ad_hoc)
    return len(results) == 0


def _safe_emit_boundary(buffer: str) -> int:
    """Index up to which it is safe to emit: hold back from the EARLIEST '[' that has
    no matching ']' yet -- it could still complete into a placeholder in a later chunk.
    Bracket-matched with a stack so an unrelated closed bracket ([1], another placeholder)
    later in the buffer cannot cause a still-open earlier placeholder to be flushed."""
    stack: list[int] = []
    for i, ch in enumerate(buffer):
        if ch == "[":
            stack.append(i)
        elif ch == "]" and stack:
            stack.pop()
    return stack[0] if stack else len(buffer)


def _rehydrate_apply(buffer: str, reverse_map: dict[str, str]) -> str:
    for ph, original in reverse_map.items():
        buffer = buffer.replace(ph, original)
    return buffer


def _rehydrate_step(buffer: str, reverse_map: dict[str, str]) -> tuple[str, str]:
    """Apply the reverse map, then split into (safe-to-emit, held-remainder)."""
    buffer = _rehydrate_apply(buffer, reverse_map)
    cut = _safe_emit_boundary(buffer)
    return buffer[:cut], buffer[cut:]


def rehydrate(chunks: Iterable[str], reverse_map: dict[str, str]) -> Iterator[str]:
    buffer = ""
    for chunk in chunks:
        buffer += chunk
        emit, buffer = _rehydrate_step(buffer, reverse_map)
        if emit:
            yield emit
    if buffer:
        yield _rehydrate_apply(buffer, reverse_map)


async def rehydrate_async(chunks: AsyncIterator[str], reverse_map: dict[str, str]) -> AsyncIterator[str]:
    buffer = ""
    async for chunk in chunks:
        buffer += chunk
        emit, buffer = _rehydrate_step(buffer, reverse_map)
        if emit:
            yield emit
    if buffer:
        yield _rehydrate_apply(buffer, reverse_map)
