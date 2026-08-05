# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pytest

from app.generation.formats import (
    EXPOSED_FORMATS,
    FORMATS,
    format_section_instructions,
    note_contains_all_sections,
)


def test_pirp_and_soap_exposed():
    assert EXPOSED_FORMATS == ["PIRP", "SOAP"]
    assert "PIRP" in FORMATS and "SOAP" in FORMATS

def test_all_seven_defined():
    assert set(FORMATS) == {"SOAP", "DAP", "BIRP", "PIRP", "GIRP", "SBAR", "FOCUS"}

def test_pirp_sections_exact():
    assert FORMATS["PIRP"].sections == ["Problem", "Intervention", "Response", "Plan"]

def test_instructions_list_headings_in_order():
    instr = format_section_instructions("SOAP")
    for h in ["Subjective", "Objective", "Assessment", "Plan"]:
        assert f"**{h}**" in instr
    assert instr.index("**Subjective**") < instr.index("**Plan**")

def test_unknown_format_raises():
    with pytest.raises(ValueError):
        format_section_instructions("XYZ")

def test_note_contains_all_sections_guard():
    good = "**Problem**\nx\n**Intervention**\ny\n**Response**\nz\n**Plan**\nw"
    assert note_contains_all_sections(good, "PIRP") is True
    bad_defaulted_to_soap = "**Subjective**\nx\n**Plan**\ny"  # the ClientNote bug shape
    assert note_contains_all_sections(bad_defaulted_to_soap, "PIRP") is False
