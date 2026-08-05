# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The deterministic known-Client-entity floor the anonymization firewall needs.

Given a client record, produce the identifying strings (name, identifier, and the
date of birth in several textual formats) that seed the gateway firewall's known-entity
recognizer. This is a SAFETY floor: it is what guarantees this client's name/id are
masked even if Presidio's NER misses them. It names no provider (boundary-clean)."""

from datetime import date


def client_known_entities(client: dict) -> list[str]:
    out: list[str] = []
    for key in ("name", "identifier"):
        val = (client.get(key) or "").strip()
        if val:
            out.append(val)
    dob = client.get("date_of_birth")
    if isinstance(dob, date):
        # %-d is platform-specific (Linux/macOS); build "Month D, YYYY" without it to be safe.
        month_day_year = f"{dob:%B} {dob.day}, {dob.year}"
        out.extend([
            dob.isoformat(),
            dob.strftime("%m/%d/%Y"),
            f"{dob.month}/{dob.day}/{dob:%y}",
            month_day_year,
        ])
    # De-dupe while preserving order.
    seen: set[str] = set()
    deduped: list[str] = []
    for e in out:
        if e not in seen:
            seen.add(e)
            deduped.append(e)
    return deduped
