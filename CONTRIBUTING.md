# Contributing to TherapyNotes

Thanks for considering a contribution. This is a psychotherapy documentation platform — the bar
for correctness and data hygiene is higher than most software, because the failure modes involve
real clients' clinical records. Please read this whole document before opening a PR.

## Getting set up

See [`docs/DEVELOPMENT.md`](./docs/DEVELOPMENT.md) for the full onboarding guide: prerequisites,
`make setup`, running the stack, running tests, and the architecture overview. Also read
[`docs/HONEST-STATE.md`](./docs/HONEST-STATE.md) before you start — it's the authoritative record
of what's actually built versus scaffolded, so you don't build on top of something that only looks
finished.

## How to propose a change

1. **Open an issue first** for anything non-trivial (new feature, architectural change, anything
   touching the gateway boundary or the data model) so the approach can be discussed before code
   is written. Small, obvious fixes (typos, a failing test, a clear bug with an obvious fix) can
   go straight to a PR.
2. **One logical change per PR.** Keep PRs reviewable; split unrelated changes.
3. **Write or update tests** for the behavior you're changing. This project favors
   test-driven, deterministic-first development — tests exist to make claims checkable, not to be
   worked around.
4. **If your change is an architectural decision** (a new service, a new external dependency, a
   change to the trust boundary, a new data-handling pattern), write an ADR in
   `docs/decisions/` following the existing numbering and format (see `ADR-0001` through
   `ADR-0006` for the template: Status/Date/Deciders/Relates-to table, Context, Decision,
   Consequences). Decisions that affect what's real vs. scaffolded should also update
   `docs/HONEST-STATE.md` in the same PR.
5. **Update `docs/HONEST-STATE.md`** whenever your change makes something real that was previously
   a stub, or introduces a new stub/placeholder. Amber-over-false-green is a hard rule here (see
   below) — a green checkmark that isn't backed by an exercised code path is worse than an honest
   amber one.

## Rules contributors must honor

### Determinism-first

Prefer deterministic, testable logic over model-judgment wherever a deterministic path exists.
Where a model has to be in the loop (generation, fallback judging), the deterministic path should
run first and the model-based path should be the documented fallback, not the primary mechanism —
see `ADR-0005`'s verification cascade for the pattern this project follows. Don't add a
model-in-the-loop step where a straightforward function would do the same job more predictably.

### PHI hygiene

This system is designed to store and process real clients' protected health information (PHI) in
production. In development and in code:

- **Never log a prompt, a response body, or any client-record field content.** Logging is
  restricted to status codes, exception types, and non-content metadata (see
  `services/api/app/generate.py` for the existing pattern: PHI-safe log lines only).
  `docs/HONEST-STATE.md` documents this as an enforced discipline, not an aspiration.
  **Regressions here are treated with the same severity as a security bug in general.**
- **Never commit real or realistic client data** — fixtures, test data, and example records must
  be obviously synthetic.
- **Respect the gateway boundary** (ADR-0002): `services/api` (and any future clinical service)
  must never import a provider SDK, hold a provider key, or reference a model endpoint directly.
  All inference goes through the gateway's HTTP API. This is enforced by
  `services/api/tests/test_boundary.py` — if it fails on your PR, the fix is almost always to
  route your change through the gateway, not to adjust the test.
- **Never make cloud egress silently succeed for an unsupported tier.** An unsupported/not-yet-built
  tier or provider must refuse honestly (currently `501`), never silently fall back to local or
  pretend to have called out.

### Determinism + PHI-hygiene apply to tests too

Test fixtures should be synthetic and deterministic; don't write a test that depends on a live
model's non-deterministic output for pass/fail unless that's specifically what's being tested
(and even then, prefer asserting on structural/shape properties over exact text).

## Release gates: the two P0 suites

Two suites are named release-blocking in the PRD, and both are now **wired and run in CI**
(`.github/workflows/ci.yml`, the `python` job) against the verified-quotation engine and the
deterministic safety-lexicon floor:

- **P0-1 (fabrication-adversarial, `tests/fabrication_adversarial/`):** the system must never quote
  or attribute anything to a client's record unless that text appears verbatim in that specific
  client's record.
- **P0-2 (safety-recall, `tests/safety_recall/`):** safety-critical statements (suicidal/homicidal
  ideation, self-harm, plans and means, abuse disclosures, risk to others) must never be silently
  dropped or summarized away. (The deterministic lexicon floor is the CI gate; model-augmented
  recall on indirect phrasing is a separate on-hardware eval — see `docs/HONEST-STATE.md`.)

**A regression in either is release-blocking**, full stop — not a metric to trade off against
velocity or convenience. If your change touches generation, quotation attribution, or
safety-content handling, reason about both commitments explicitly in your PR description.

## Contribution licensing

This project is dual-licensed (see [`docs/decisions/ADR-0004-licensing.md`](./docs/decisions/ADR-0004-licensing.md)):
the open-source edition is **AGPL-3.0-or-later**, `Copyright (c) 2026 Tucuxi, Inc.`; Tucuxi, Inc.
separately offers a commercial license to anyone who wants to build a commercial/hosted product on
this codebase without AGPL's copyleft obligations.

By submitting a contribution, you agree it is accepted under the project's inbound license
(AGPL-3.0-or-later) as it stands today. **Whether a formal CLA (Contributor License Agreement) or
DCO (Developer Certificate of Origin) will be required going forward is an open item, flagged but
not decided in ADR-0004** — if that changes, this document will be updated and existing
contributors notified before it takes effect.

New first-party source files should carry the standard SPDX header (see any existing `.py`/`.ts`/
`.svelte` file under `services/*/app`, `services/*/tests`, or `web/src` for the exact two-line
format: `SPDX-License-Identifier: AGPL-3.0-or-later` + `Copyright (c) 2026 Tucuxi, Inc.`).

## Code review expectations

- CI (`.github/workflows/ci.yml`) must pass: `ruff check services`, both Python test suites
  (gateway + api, including the boundary test), and the compose smoke check.
- Reviewers will check `docs/HONEST-STATE.md` consistency as part of review — a PR that changes
  behavior without updating that file's relevant row(s) will likely be asked to update it before
  merge.
