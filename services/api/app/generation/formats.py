# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from dataclasses import dataclass


@dataclass(frozen=True)
class NoteFormat:
    id: str
    name: str
    focus: str
    sections: list[str]


FORMATS: dict[str, NoteFormat] = {
    "SOAP": NoteFormat("SOAP", "Subjective, Objective, Assessment, Plan", "Widely used; insurance-friendly",
                       ["Subjective", "Objective", "Assessment", "Plan"]),
    "DAP": NoteFormat("DAP", "Data, Assessment, Plan", "Streamlined alternative to SOAP",
                      ["Data", "Assessment", "Plan"]),
    "BIRP": NoteFormat("BIRP", "Behavior, Intervention, Response, Plan", "Emphasizes behavior change",
                       ["Behavior", "Intervention", "Response", "Plan"]),
    "PIRP": NoteFormat("PIRP", "Problem, Intervention, Response, Plan", "Problem-first",
                       ["Problem", "Intervention", "Response", "Plan"]),
    "GIRP": NoteFormat("GIRP", "Goal, Intervention, Response, Plan", "Highlights goals upfront",
                       ["Goal", "Intervention", "Response", "Plan"]),
    "SBAR": NoteFormat("SBAR", "Situation, Background, Assessment, Recommendation", "Handoff/communication",
                       ["Situation", "Background", "Assessment", "Recommendation"]),
    "FOCUS": NoteFormat("FOCUS", "Focus, Observe, Client Response, Utilize, Specify", "Specialty/rehab",
                        ["Focus", "Observe", "Client Response", "Utilize", "Specify"]),
}

# M1a exposes only these two in the UI; the rest are defined for later milestones.
EXPOSED_FORMATS: list[str] = ["PIRP", "SOAP"]


def format_section_instructions(format_id: str) -> str:
    fmt = FORMATS.get(format_id)
    if fmt is None:
        raise ValueError(f"unknown note format: {format_id}")
    lines = [f"Use the {fmt.id} format with these EXACT sections, in this order:"]
    for s in fmt.sections:
        lines.append(f"**{s}**\n[content for {s}]")
    return "\n".join(lines)


def note_contains_all_sections(note_text: str, format_id: str) -> bool:
    fmt = FORMATS.get(format_id)
    if fmt is None:
        raise ValueError(f"unknown note format: {format_id}")
    return all(f"**{s}**" in note_text for s in fmt.sections)
