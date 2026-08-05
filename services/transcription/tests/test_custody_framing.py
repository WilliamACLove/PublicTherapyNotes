# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The custody-framing ban, enforced structurally on transcription source.

The doctrine (2026-07-27, `aae0139`): the product says where material lives by CUSTODY
("equipment you control"), never by LOCATION ("on this device"). On a LAN or appliance
deployment the note, the model and the provider keys live on the server, not on the machine
running the browser — so location framing is false there, and that is the deployment this
product is built toward.

Structural for the same reason as the web-side twin (`web/src/lib/custody-framing.test.ts`):
the 2026-07-27 sweep enumerated the sites it knew about and added a per-site assertion to
each, and five user-facing sites it had not enumerated went on making the banned claim for
four days afterwards. A message written tomorrow cannot opt out of this one.

Third of three siblings: `services/api/tests/test_custody_framing.py` and
`web/src/lib/custody-framing.test.ts`. Added 2026-08-01 to close a COVERAGE gap, not a defect —
this service ships no user-facing string today. That is exactly why it is worth pinning: the
service that handles the raw audio is the one where a reassuring sentence about where that audio
lives would be most tempting to write, and it was the only service outside the ban.
"""
import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parents[1] / "app"

#: Location framing. Narrow by design — these match the CLAIM forms, not every incidental use
#: of the word "device", so internal prose about the egress boundary ("would this leave the
#: device?", `anonymization/eligibility.py`) is not swept up. That phrasing family appears only
#: in comments and docstrings, never in a string a therapist reads.
BANNED = [
    (re.compile(r"on (your|this) (device|computer)", re.IGNORECASE), 'location framing — use "equipment you control"'),
    (re.compile(r"on-device", re.IGNORECASE), 'location framing — name the component ("the privacy firewall")'),
    (re.compile(r"(never leaves|stays on) your (device|computer)", re.IGNORECASE), "location framing — say what stays in your custody"),
]

#: Every legitimate hit, enumerated, each justified on its own line. Empty today: no api
#: string has a true reason to name a location. A category-level waiver is how a false claim
#: rides in behind a true one, so entries here are (path, snippet, why) or nothing.
ALLOWED: list[tuple[str, str, str]] = []


def _scan() -> list[str]:
    hits = []
    for path in sorted(SRC.rglob("*.py")):
        if "migrations" in path.parts:
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            for pattern, why in BANNED:
                if not pattern.search(line):
                    continue
                rel = path.relative_to(SRC.parent)
                if any(str(rel) == a[0] and a[1] in line for a in ALLOWED):
                    continue
                hits.append(f"{rel}:{lineno}\n    {line.strip()}\n    -> {why}")
    return hits


def test_transcription_source_makes_no_location_claim():
    offenders = _scan()
    assert not offenders, "custody framing, never location framing:\n" + "\n".join(offenders)


def test_every_allowance_still_matches_a_real_line():
    """An allowance whose line was rewritten or deleted must be removed, not left widening
    the hole for the next line that happens to contain its snippet."""
    stale = []
    for rel, snippet, _why in ALLOWED:
        path = SRC.parent / rel
        if not path.exists() or snippet not in path.read_text():
            stale.append(f"{rel} — no line matches: {snippet!r}")
    assert not stale, "stale allowances:\n" + "\n".join(stale)


def test_the_scan_reaches_real_source():
    """A mis-rooted scan would make the ban above pass vacuously."""
    files = [p for p in SRC.rglob("*.py") if "migrations" not in p.parts]
    assert len(files) >= 1
    assert (SRC / "main.py") in files
