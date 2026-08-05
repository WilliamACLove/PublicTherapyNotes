# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The three-level retention resolver: activity -> client -> app_user, first non-None wins.

Table-driven over EVERY combination so no level can silently stop being consulted. This is
the single place the precedence rule is expressed; sign() and the API both read it.
"""
import dataclasses
import itertools

import pytest

from app.retention import RetentionDecision, resolve_retention

LEVELS = [None, True, False]


def _expected(activity, client, user):
    """Independent restatement of the rule — deliberately NOT the implementation."""
    for level in (activity, client, user):
        if level is not None:
            return level
    return user


@pytest.mark.parametrize("activity,client", list(itertools.product(LEVELS, LEVELS)))
@pytest.mark.parametrize("user", [True, False])
def test_therapist_source_precedence(activity, client, user):
    got = resolve_retention(
        activity_therapist=activity, activity_transcript=None,
        client_therapist=client, client_transcript=None,
        user_therapist=user, user_transcript=False,
    )
    assert got.therapist_source is _expected(activity, client, user)


@pytest.mark.parametrize("activity,client", list(itertools.product(LEVELS, LEVELS)))
@pytest.mark.parametrize("user", [True, False])
def test_transcript_precedence(activity, client, user):
    got = resolve_retention(
        activity_therapist=None, activity_transcript=activity,
        client_therapist=None, client_transcript=client,
        user_therapist=True, user_transcript=user,
    )
    assert got.transcript is _expected(activity, client, user)


def test_the_two_sources_are_independent():
    """Per-source granularity (D3): resolving one must never leak into the other."""
    got = resolve_retention(
        activity_therapist=True, activity_transcript=False,
        client_therapist=False, client_transcript=True,
        user_therapist=False, user_transcript=True,
    )
    assert got == RetentionDecision(therapist_source=True, transcript=False)


def test_all_null_overrides_fall_through_to_the_workspace_default():
    got = resolve_retention(
        activity_therapist=None, activity_transcript=None,
        client_therapist=None, client_transcript=None,
        user_therapist=True, user_transcript=False,
    )
    assert got == RetentionDecision(therapist_source=True, transcript=False)


def test_decision_is_immutable():
    got = resolve_retention(
        activity_therapist=None, activity_transcript=None,
        client_therapist=None, client_transcript=None,
        user_therapist=True, user_transcript=False,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        got.therapist_source = False  # frozen dataclass
