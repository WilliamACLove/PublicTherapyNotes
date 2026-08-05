# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
"""Mindmap Slice 5b: the fixed set of category framework presets a clinician can choose per client.
Two curated presets, no user-defined sets. The category vocabulary the local model proposes from is
the only thing a framework changes — categories remain an AI-suggested/editable tier (not asserted
fact). Keep in sync with web/src/lib/api/mindmap.ts::MINDMAP_FRAMEWORKS."""

FRAMEWORKS: dict[str, dict] = {
    "narrative5": {"name": "Narrative 5", "categories": ["Narratives", "Beliefs", "Strategies", "Needs", "Values"]},
    "cbt": {"name": "CBT", "categories": ["Thoughts", "Emotions", "Behaviors", "Triggers", "Coping"]},
}
DEFAULT_FRAMEWORK = "narrative5"
# union, order-preserving (narrative5 then cbt); the accepted set for a node's category (any preset)
ALL_CATEGORIES: list[str] = [c for f in FRAMEWORKS.values() for c in f["categories"]]


def framework_categories(framework_id: str | None) -> list[str]:
    """Categories for a framework id; fail-safe fallback to the default for unknown/None."""
    return FRAMEWORKS.get(framework_id or DEFAULT_FRAMEWORK, FRAMEWORKS[DEFAULT_FRAMEWORK])["categories"]


def is_valid_framework(framework_id: str) -> bool:
    return framework_id in FRAMEWORKS
