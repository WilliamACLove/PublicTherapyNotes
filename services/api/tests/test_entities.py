# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from datetime import date

from app.generation.entities import client_known_entities


def test_includes_name_and_identifier_and_dob_formats():
    got = client_known_entities({
        "name": "Jordan Vance", "identifier": "MRN-77", "date_of_birth": date(1988, 3, 14),
    })
    assert "Jordan Vance" in got
    assert "MRN-77" in got
    assert "1988-03-14" in got
    assert "03/14/1988" in got
    assert "3/14/88" in got
    assert "March 14, 1988" in got


def test_empty_client_returns_empty_list():
    assert client_known_entities({"name": "", "identifier": "", "date_of_birth": None}) == []


def test_skips_blank_fields_and_dedupes():
    got = client_known_entities({"name": "  ", "identifier": "A1", "date_of_birth": None})
    assert got == ["A1"]
