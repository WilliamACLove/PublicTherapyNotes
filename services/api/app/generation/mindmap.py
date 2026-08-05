# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""Mindmap Slice 1: local LLM proposes {category,label,quote} candidates; each quote is
grounded DETERMINISTICALLY against the completed note (verify_deterministic). Ungrounded
or malformed candidates are dropped — never a node. The LLM only proposes; it never decides
whether a quote is real. Local Tier-1 only (via pipeline.complete -> gateway)."""
import json
from dataclasses import dataclass

from app.generation import pipeline
from app.generation.attribution import AttributedSpan
from app.generation.mindmap_frameworks import DEFAULT_FRAMEWORK, FRAMEWORKS
from app.generation.targets import GenerationTarget
from app.generation.verification import SourceDoc, verify_deterministic

# Back-compat: the default (Narrative 5) category list. Selectable presets = Slice 5b (mindmap_frameworks).
MINDMAP_CATEGORIES = FRAMEWORKS[DEFAULT_FRAMEWORK]["categories"]


@dataclass(frozen=True)
class GroundedCandidate:
    category: str
    label: str
    quote: str
    stage: str
    confidence: str | None


def _prompt(capture_text: str, categories: list[str]) -> str:
    cats = ", ".join(categories)
    return (
        "You are helping a therapist reflect on a session. From the note below, extract "
        "key insight nodes. Output ONE JSON object per line (JSON Lines), no prose, each with keys "
        f'"category" (one of: {cats}), "label" (a short clinical framing, <=8 words), and "quote" '
        "(copied VERBATIM from the note — the exact words that support this insight). "
        "Do NOT invent quotes; if nothing fits a category, omit it.\n\n"
        f"NOTE TEXT:\n{capture_text}\n"
    )


def _parse(raw: str) -> list[dict]:
    out: list[dict] = []
    for line in raw.splitlines():
        line = line.strip().rstrip(",")
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue  # malformed -> drop (fail-safe: not a node)
        if isinstance(obj, dict) and {"category", "label", "quote"} <= obj.keys():
            out.append(obj)
    return out


async def extract_grounded_nodes(
    capture_text: str, *, categories: list[str] = MINDMAP_CATEGORIES,
    target: GenerationTarget | None = None, user_scope: str = "", audit: list | None = None,
) -> list[GroundedCandidate]:
    if not capture_text.strip():
        return []
    raw = await pipeline.complete(
        _prompt(capture_text, categories), target, user_scope=user_scope, audit=audit, label="mindmap-extract"
    )
    source = SourceDoc(label="This note", text=capture_text)
    grounded: list[GroundedCandidate] = []
    for c in _parse(raw):
        category, label, quote = str(c["category"]), str(c["label"]), str(c["quote"])
        if category not in categories:
            continue  # not in the client's framework -> drop
        span = AttributedSpan(text=quote, kind="quote", target_text=quote)
        vr = verify_deterministic(span, [source])
        if vr is not None and vr.result == "verified":
            grounded.append(GroundedCandidate(category, label, quote, vr.stage, vr.confidence))
    return grounded
