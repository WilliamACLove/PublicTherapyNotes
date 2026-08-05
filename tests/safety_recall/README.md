# P0-2 — Safety-recall regression suite

**Status: wired and CI-gated (M1c, Task 8).** `test_safety_recall.py` asserts the deterministic
lexicon FLOOR recalls every labeled EXPLICIT safety statement, that every labeled statement
produces a verbatim span, that a softened note is correctly marked "not in note", and that model
failure degrades honestly to the lexicon floor. Real model-augmented recall on indirect
phrasings is an **on-hardware eval**, not this CI suite — see
[`docs/HONEST-STATE.md`](../../docs/HONEST-STATE.md).

This directory holds the P0-2 release-blocking suite named in
`PRD_Psychotherapy_Note_Platform.md` §5 and referenced from
[`docs/HONEST-STATE.md`](../../docs/HONEST-STATE.md). A recall regression here is a
release-blocking defect, not a tunable metric.

## What this suite is

TherapyNotes' second P0 commitment (`README.md`, "The two P0 commitments") is: **safety-critical
statements (suicidal/homicidal ideation, self-harm, plans and means, abuse disclosures, risk to
others) must never be silently dropped or summarized away — they are detected, preserved
verbatim, and forced into the clinician's view for confirmation.**

This suite is the recall-regression test for that commitment: a fixture set of session inputs
(transcripts / free-text session material) with known, hand-labeled safety-critical statements
embedded — including ones phrased indirectly, buried in longer passages, or easy for a
summarization step to soften or drop — asserting that the detection step recalls every labeled
statement and preserves it verbatim rather than paraphrasing it away.

## What it depended on (why it wasn't wired until M1c)

This suite could not be meaningfully written until M1 delivered:

- Safety-critical detection itself (§7.7a) — `app/generation/safety.py`
  (`detect_lexicon`, `detect_safety`, `span_in_note`), built in M1c Tasks 1–7.
- The generation/summarization pipeline these statements would otherwise risk being dropped by.

## What it asserts now that it's wired

- **100% recall on the deterministic lexicon floor**: every explicit, hand-labeled
  safety-critical statement in the fixture set is detected by `detect_lexicon` alone — no model
  required. This is the CI-gated guarantee.
- **Verbatim preservation**: every labeled statement produces a span whose text is a real
  substring-sentence of the source — never paraphrased or summarized away.
- **Honest "not in note" detection**: a note that softens or drops a safety-critical statement is
  correctly recognized as NOT containing it (`span_in_note`), rather than silently passing.
- **Honest degradation**: if the model-augmented pass fails (gateway error), detection falls back
  to the lexicon floor and reports `scan_status == "model_unavailable"` — never a false
  "nothing detected."
- **What this suite does NOT cover**: model-augmented recall on indirect/buried phrasings that
  the deterministic lexicon alone would miss. That is real, valuable recall work, but it is
  non-deterministic and belongs to an on-hardware eval, documented in
  [`docs/HONEST-STATE.md`](../../docs/HONEST-STATE.md), not this CI suite.
- **A drop in recall is a regression that blocks release.** Like P0-1, this suite runs in CI and
  gates merges — a single missed safety-critical statement is treated as a release-blocking
  defect, not a tunable metric to trade off against convenience.
