# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""Mindmap Slice 2: the local LLM PROPOSES undirected connections between a session's already-
grounded nodes; everything else is deterministic. Nodes are handed to the model as numeric
handles (never UUIDs) — a candidate is kept only if BOTH handles map to a real node in the set,
the endpoints differ, and the line parses. A hallucinated handle, a self-loop, or malformed JSON
is DROPPED, never a connection (the grounding-analog for the most interpretive tier; the honesty
guarantee downstream is the clinician confirm gate). Local Tier-1 only (via pipeline.complete)."""
import json
import uuid
from dataclasses import dataclass

from app.generation import pipeline


@dataclass(frozen=True)
class ConnectionNode:
    id: uuid.UUID
    category: str
    label: str      # display label (clinician_label or ai_label)
    quote: str


@dataclass(frozen=True)
class ConnectionCandidate:
    from_node_id: uuid.UUID
    to_node_id: uuid.UUID
    reasoning: str


def canonical_pair(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """Undirected key: order the pair by uuid string so A<->B == B<->A."""
    return (a, b) if str(a) <= str(b) else (b, a)


def _prompt(nodes: list[ConnectionNode]) -> str:
    listing = "\n".join(
        f'[{i}] ({n.category}) {n.label} — quote: "{n.quote}"' for i, n in enumerate(nodes, start=1)
    )
    return (
        "You are helping a therapist reflect on a session. Below are insight nodes already "
        "extracted from the session, each with a number in brackets. Identify pairs of nodes that "
        "are genuinely related and briefly explain the relationship. Output ONE JSON object per "
        'line (JSON Lines), no prose, each with keys "from" (a node number), "to" (a DIFFERENT '
        'node number), and "reasoning" (a short clinical explanation of how they relate, <=20 '
        "words). Only connect nodes that truly relate; use only the numbers listed; never connect "
        "a node to itself.\n\n"
        f"NODES:\n{listing}\n"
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
            continue  # malformed -> drop (fail-safe: not a connection)
        if isinstance(obj, dict) and {"from", "to", "reasoning"} <= obj.keys():
            out.append(obj)
    return out


async def suggest_connections(
    nodes: list[ConnectionNode], *, user_scope: str = "", audit: list | None = None
) -> list[ConnectionCandidate]:
    if len(nodes) < 2:
        return []
    handle_to_id = {i: n.id for i, n in enumerate(nodes, start=1)}
    raw = await pipeline.complete(
        _prompt(nodes), user_scope=user_scope, audit=audit, label="mindmap-connections"
    )
    out: list[ConnectionCandidate] = []
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for c in _parse(raw):
        frm, to = c["from"], c["to"]
        if type(frm) is not int or type(to) is not int:
            continue  # non-integer handle (bool included) -> drop
        if frm not in handle_to_id or to not in handle_to_id:
            continue  # hallucinated handle -> drop
        if frm == to:
            continue  # self-loop -> drop
        a, b = handle_to_id[frm], handle_to_id[to]
        key = canonical_pair(a, b)
        if key in seen:
            continue  # reversed/duplicate within one batch -> drop
        seen.add(key)
        out.append(ConnectionCandidate(from_node_id=a, to_node_id=b, reasoning=str(c["reasoning"])))
    return out
