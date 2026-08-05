# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""Mindmap Slice 4b: the local LLM PROPOSES that a fresh verbatim quote from THIS session
reinforces an EXISTING node. Existing nodes are handed as numeric handles (never UUIDs); a
candidate is kept only if its target handle maps to a real node, the line parses, and the required
keys are present. A hallucinated/non-integer handle or malformed JSON is DROPPED. This module does
NOT decide whether the quote is real — the route grounds each quote deterministically against the
session text (grounding-analog) and drops the ungrounded; attaching-to-node-X is then the clinician's
confirm gate. Local Tier-1 only (via pipeline.complete)."""
import json
import uuid
from dataclasses import dataclass

from app.generation import pipeline
from app.generation.targets import GenerationTarget


@dataclass(frozen=True)
class ReinforceTarget:
    id: uuid.UUID
    category: str
    label: str      # display label (clinician_label or ai_label)
    quote: str      # the node's primary (earliest) grounded quote, for the model's context


@dataclass(frozen=True)
class ReinforceCandidate:
    target_node_id: uuid.UUID
    quote: str          # claimed verbatim span from THIS session (grounded by the route, not here)
    reasoning: str


def _prompt(capture_text: str, targets: list[ReinforceTarget]) -> str:
    listing = "\n".join(
        f'[{i}] ({t.category}) {t.label} — earlier quote: "{t.quote}"'
        for i, t in enumerate(targets, start=1)
    )
    return (
        "You are helping a therapist reflect on a NEW session in the context of themes already "
        "recorded for this client. Below are existing insight nodes, each with a number in brackets, "
        "then the new session text. Identify places where the NEW session REINFORCES an existing "
        "theme. Output ONE JSON object per line (JSON Lines), no prose, each with keys "
        '"target" (an existing node NUMBER), "quote" (copied VERBATIM from the NEW SESSION TEXT — '
        'the exact words that reinforce that theme), and "reasoning" (a short clinical explanation, '
        "<=20 words). Do NOT invent quotes; use only the numbers listed; if nothing reinforces a "
        "theme, output nothing.\n\n"
        f"EXISTING NODES:\n{listing}\n\n"
        f"NEW SESSION TEXT:\n{capture_text}\n"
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
            continue  # malformed -> drop (fail-safe: not a reinforcement)
        if isinstance(obj, dict) and {"target", "quote", "reasoning"} <= obj.keys():
            out.append(obj)
    return out


async def extract_reinforcements(
    capture_text: str, targets: list[ReinforceTarget], *,
    target: GenerationTarget | None = None, user_scope: str = "", audit: list | None = None,
) -> list[ReinforceCandidate]:
    if not capture_text.strip() or not targets:
        return []
    handle_to_id = {i: t.id for i, t in enumerate(targets, start=1)}
    raw = await pipeline.complete(
        _prompt(capture_text, targets), target, user_scope=user_scope, audit=audit, label="mindmap-reinforce"
    )
    out: list[ReinforceCandidate] = []
    seen: set[tuple[uuid.UUID, str]] = set()
    for c in _parse(raw):
        target = c["target"]
        if type(target) is not int:
            continue  # non-integer handle (bool included) -> drop
        if target not in handle_to_id:
            continue  # hallucinated handle -> drop
        node_id = handle_to_id[target]
        quote = str(c["quote"])
        key = (node_id, quote)
        if key in seen:
            continue  # duplicate (target, quote) within one batch -> drop
        seen.add(key)
        out.append(ReinforceCandidate(target_node_id=node_id, quote=quote, reasoning=str(c["reasoning"])))
    return out
