#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
#
# Provision TherapyNotes users (no HTTP self-registration exists — auth foundation, sub-project A).
# Runs the management CLI inside the api container. Examples:
#   scripts/manage-users.sh create-user --username alice --display-name "Alice"
#   scripts/manage-users.sh list-users
set -euo pipefail
exec docker compose exec api python -m app.manage "$@"
