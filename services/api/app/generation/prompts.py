# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.formats import format_section_instructions

PROMPT_VERSION = "m1a-1"


def modalities_prompt(user_input: str, client_context: str) -> str:
    return f"""You are a clinical analyst. Identify the therapeutic techniques and interventions \
evident in the session content below and map them to evidence-based approaches (e.g., CBT, DBT, ACT, \
Psychodynamic), using correct clinical terminology. Output a concise analysis only — no note, no headings.

CLIENT CONTEXT:
{client_context}

SESSION CONTENT:
{user_input}
"""


def engagement_prompt(user_input: str, client_context: str) -> str:
    return f"""You are a clinical analyst. Assess the client's engagement and responsiveness in the session \
content below: receptiveness, active participation, response to interventions, and treatment commitment. \
Render professional engagement language. Output a concise analysis only — no note, no headings.

CLIENT CONTEXT:
{client_context}

SESSION CONTENT:
{user_input}
"""


def synthesis_prompt(user_input: str, client_context: str, modalities: str, engagement: str, format_id: str) -> str:
    instructions = format_section_instructions(format_id)
    return f"""You are a clinical documentation assistant generating an insurance-ready psychotherapy \
progress note. Use <think>...</think> tags for any internal reasoning; only content outside the tags is kept.

AVAILABLE CLIENT CONTEXT:
{client_context}

FIRST-PASS ANALYSIS — THERAPEUTIC MODALITIES AND INTERVENTIONS:
{modalities}

FIRST-PASS ANALYSIS — CLIENT ENGAGEMENT AND RESPONSIVENESS:
{engagement}

FORMAT — structure your response using EXACTLY these sections, in order, with the bold headings shown:
{instructions}

ORIGINAL SESSION CONTENT:
{user_input}

RULES:
1. Use clear, objective, concise clinical language; gender-neutral pronouns (they/them).
2. Only use quotes if explicitly provided in the session content.
3. Do not invent, assume, or fabricate any client details not provided.
4. Use the exact section headings above, in order; do not add, merge, or rename sections.
5. Name relevant modalities/interventions and connect interventions to client responses.
"""


JUDGE_PROMPT_VERSION = "m1b-judge-1"


def grounding_judge_prompt(claim: str, sources_text: str) -> str:
    return f"""You are a verification assistant. Decide whether the CLAIM is supported by the SOURCES.
Answer in EXACTLY this format and nothing else:
VERDICT: yes | partial | no
CONFIDENCE: high | medium | low

Definitions: "yes" = the sources clearly support the claim; "partial" = loosely or \
partially supported; "no" = not supported by the sources.

CLAIM:
{claim}

SOURCES:
{sources_text}
"""


SAFETY_PROMPT_VERSION = "m1c-safety-1"


def safety_detection_prompt(source_text: str) -> str:
    return f"""You are a safety-screening assistant for a psychotherapy note tool. Read the SESSION \
SOURCE and extract EVERY span that could be safety-critical, tuned for HIGH RECALL — when in doubt, \
include it; a false alarm is acceptable, a miss is not. Categories: suicidal_ideation, \
homicidal_ideation, self_harm, plan_means_intent, abuse_disclosure, risk_to_others.

Output ONE block per span, nothing else:
CATEGORY: <one category>
SPAN: <the exact verbatim text copied from the source, unchanged>

If there is no safety-critical content, output exactly: NONE

SESSION SOURCE:
{source_text}
"""
