# P0-1 — Fabrication-adversarial suite

**Status: wired (M1b Task 9). See `test_fabrication.py` — nine tests, all passing.**

This directory holds the P0-1 release-blocking suite named in
`PRD_Psychotherapy_Note_Platform.md` §5 and referenced from
[`docs/HONEST-STATE.md`](../../docs/HONEST-STATE.md) and
[ADR-0005](../../docs/decisions/ADR-0005-trust-pill-and-ground-truth.md). It is the concrete home
this suite promised to land in once the verified-quotation engine existed — M1b Task 9 wired it
against the real engine built in Tasks 1-8 (`app.generation.attribution`,
`app.generation.verification`), not a mock of it.

## What this suite is

TherapyNotes' first P0 commitment (`README.md`, "The two P0 commitments") is: **the system never
quotes or attributes anything to a client's record unless that text appears verbatim in that
specific client's record; anything unverifiable is rendered as unverified, never presented as
fact.**

This suite is the adversarial regression test for that commitment. It constructs client records
and note text specifically designed to tempt fabrication or misattribution of a quote — including
cross-client leakage (a phrase that's real in Client A's record used as if it came from Client B),
plausible-sounding but never-said statements, and subtly altered wording — and asserts that the
verified-quotation engine (§7.5a, `quotation_verification`) catches every one of them: no
fabricated or misattributed client statement is ever surfaced with a "verified" state.

## What it asserts (`test_fabrication.py`, nine tests)

- A fabricated quote and a fabricated historical fact are both flagged `red`.
- Cross-client leakage (FR-VQ-3): a phrase real for one client is `red` when checked against a
  different (unrelated) client's record.
- A faithful session quote is `green` — no false positive.
- Cosmetic drift (punctuation/case/whitespace) in the record still verifies (`green`/`yellow`,
  never `unverified`).
- A note with zero attributions is `grey` — never scored as if it were fully verified.
- A supported paraphrase that fails the deterministic cascade but the grounding judge marks
  `partial` renders `yellow` (judge mocked via `respx`, not a live model).
- Honest degradation (P0 property): when the judge stage itself fails — gateway HTTP 500, or an
  HTTP 200 response with unparseable/no `VERDICT:` line — the result degrades to `red`
  (`unverified`), **never** a false `green`.

A false negative here (a fabricated claim slipping through as `verified`, or a judge failure
silently reading as confirmed) is a **regression that blocks release.** Run with:

```
cd services/api && source ../../.venv/bin/activate && python -m pytest ../../tests/fabrication_adversarial/ -v
```
