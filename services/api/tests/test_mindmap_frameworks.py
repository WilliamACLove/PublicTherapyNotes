# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.mindmap_frameworks import (
    ALL_CATEGORIES,
    DEFAULT_FRAMEWORK,
    FRAMEWORKS,
    framework_categories,
    is_valid_framework,
)


def test_two_presets_with_confirmed_categories():
    assert set(FRAMEWORKS) == {"narrative5", "cbt"}
    assert FRAMEWORKS["narrative5"]["categories"] == ["Narratives", "Beliefs", "Strategies", "Needs", "Values"]
    assert FRAMEWORKS["narrative5"]["name"] == "Narrative 5"
    assert FRAMEWORKS["cbt"]["categories"] == ["Thoughts", "Emotions", "Behaviors", "Triggers", "Coping"]


def test_framework_categories_falls_back_to_default_for_unknown():
    assert framework_categories("cbt") == FRAMEWORKS["cbt"]["categories"]
    assert framework_categories(None) == FRAMEWORKS[DEFAULT_FRAMEWORK]["categories"]
    assert framework_categories("nonsense") == FRAMEWORKS[DEFAULT_FRAMEWORK]["categories"]


def test_all_categories_is_the_union():
    assert ALL_CATEGORIES == [
        "Narratives", "Beliefs", "Strategies", "Needs", "Values",
        "Thoughts", "Emotions", "Behaviors", "Triggers", "Coping",
    ]


def test_is_valid_framework():
    assert is_valid_framework("narrative5") and is_valid_framework("cbt")
    assert not is_valid_framework("act")
    # No compatibility alias: the old brand id is gone, not accepted-and-normalised.
    # A write carrying it must 422 (app/clients.py:105-106). This assertion is the thing
    # that stops an alias being quietly added back later.
    assert not is_valid_framework("some-retired-preset")
