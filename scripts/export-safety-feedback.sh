#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
#
# Dump accumulated therapist safety-feedback (over-/under-calls) as JSON for CURATED
# maintainer review. Feedback is NEVER auto-applied to the detector — review this, then
# edit the lexicon/stoplist by hand and re-run the P0-2 recall suite (tests/safety_recall/).
set -euo pipefail

BASE="${API_BASE:-http://127.0.0.1:8000}"
KIND="${1:-}"   # optional: over_call | under_call
URL="$BASE/v1/safety/feedback"
[ -n "$KIND" ] && URL="$URL?kind=$KIND"

curl -fsS "$URL"
echo
