#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.
#
# One-command proof the PACKAGED stack serves the browser->api round-trip.
# Assumes `docker compose up --build -d` has been run (or run it first with --up).
set -euo pipefail

if [ "${1:-}" = "--up" ]; then
  docker compose up --build -d postgres gateway api transcription web
fi

echo "waiting for services…"
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8000/health >/dev/null \
    && curl -fsS http://127.0.0.1:8100/health >/dev/null \
    && curl -fsS http://127.0.0.1:3000/ >/dev/null; then
    break
  fi
  sleep 3
done

code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3000/api/clients)
if [ "$code" = "200" ]; then
  echo "✓ round-trip OK — browser localhost:3000/api reaches the api (HTTP $code)"
else
  echo "✗ round-trip FAILED — localhost:3000/api/clients returned $code"; exit 1
fi
