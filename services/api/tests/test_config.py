# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.config import Settings


def test_verification_judge_on_by_default():
    # M1d.2 decision D2: the fallback-only grounding judge is on by default so a
    # faithful paraphrase reads yellow, not a false red. Honest degradation (judge
    # error/unparseable -> unverified) is preserved and covered in test_verification_judge.py.
    assert Settings().verification_judge_enabled is True
