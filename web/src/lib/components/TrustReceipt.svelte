<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * The trust receipt — ADR-0005's honesty rule ("grey ≠ green") applied to
	 * exactly what M1b has behind it, no more:
	 *
	 *  - **Privacy/egress (this task):** cloud tiers are now reachable
	 *    (BYOK Anthropic et al.), so the old "everything is local" constant
	 *    would be a false green the moment a cloud model actually ran. This
	 *    line is now driven by the real `provenanceState` prop — read off
	 *    the activity's own `AuditEvent` (`services/api/app/activities.py`'s
	 *    `generate` writes `provider`/`egress`/`entities_redacted`), never
	 *    the picker's intent. Local stays the one affirmative green line;
	 *    cloud egress is calm ochre (never borrows the green treatment,
	 *    never an alarm). `provenanceState === null` (the fetch hasn't
	 *    landed yet) is the ONLY transient "Checking…" state; `no-generation`
	 *    (e.g. `amend`, which runs no model) and `no-record` (generation
	 *    markers present but pre-dating the egress keys) are TERMINAL —
	 *    neither one is a "guess", and neither one gets a clock, because
	 *    nothing is pending for them. `unavailable` (the caller's read of the
	 *    activity FAILED, `provenanceUnavailable`) is terminal for the same
	 *    reason: the caller's fetch-once latch never retries it, so it names
	 *    the absence of an answer, greyly and without a clock. See
	 *    `readProvenanceState` in `$lib/api/activities` and `egress` below.
	 *  - **Facts (this task):** driven by the API's `verification` object
	 *    (`app/verification_view.py::assemble_verification`), the real
	 *    four-state pill — never a hardcoded green. `pill_state` maps
	 *    straight to `data-state`; grey is read off `pill_state === "grey"`
	 *    (itself `counts.total === 0` server-side), never inferred client-
	 *    side from an empty-looking green. See the `PILL` table below for
	 *    the exact verbatim labels (ADR-0005's table).
	 *  - **Safety (this task):** driven by the API's `safety` object
	 *    (`app/safety_view.py::assemble_safety`), the real five-state line —
	 *    mirrors `verification`/`PILL` above: one lookup table (`SAFETY`),
	 *    `receipt_state` maps straight to `data-state`, and `null`/absent
	 *    `safety` (pre-generation, or a fetch that hasn't landed yet) keeps
	 *    the honest pending line rather than guessing. `'none'` reads *no
	 *    safety-relevant content detected*, never *the source was safe* —
	 *    same "grey ≠ green" discipline as the facts pill's grey state, so
	 *    it never borrows the facts pill's affirmative green check icon or
	 *    `text-sage` treatment; it stays calm/neutral (`CircleDashed`,
	 *    `text-ink-muted`) exactly like an unattributed note has nothing to
	 *    boast about either. `'not-checked'` (retention slice 1 fix-round) is
	 *    a DIFFERENT grey state from `'none'`: it means `amend`'s lexicon
	 *    floor never ran at all (no source text was there to scan), not that
	 *    it ran and found nothing — folding the two into one copy would be
	 *    exactly the "a scan that never ran, reported as one that came back
	 *    clean" failure this file's own discipline exists to prevent. Its
	 *    copy names the absence of a check, never a result, and never claims
	 *    *why* the source was missing (kept-but-not-joined vs. deleted vs.
	 *    never captured are indistinguishable to `amend` — see
	 *    `app/activities.py::amend`).
	 *
	 * `data-state` on every row is the honesty contract in machine-checkable
	 * form — the Playwright suite asserts on it directly rather than
	 * trusting a color alone.
	 */
	import {
		Check,
		Clock,
		CircleMinus,
		ChevronDown,
		CircleAlert,
		TriangleAlert,
		CircleDashed,
		ShieldCheck,
		CloudUpload
	} from '@lucide/svelte';
	import type {
		VerificationView,
		VerificationAttribution,
		PillState,
		SafetyView,
		SafetyReceiptState,
		ProvenanceRead,
		AttemptedEgress
	} from '$lib/api/activities';
	import { providerLabel } from '$lib/api/models';

	let {
		verification = null,
		safety = null,
		provenanceState = null,
		provenanceUnavailable = false,
		attemptedEgress = null
	}: {
		verification?: VerificationView | null;
		safety?: SafetyView | null;
		provenanceState?: ProvenanceRead | null;
		/** The read of where this note was processed FAILED — as opposed to not having landed
		 *  yet. Both arrive here as `provenanceState === null`, but only one of them is pending:
		 *  the caller's fetch-once latch means a failed read never retries, so rendering it as
		 *  "Checking…" would assert an ongoing action that will never finish — the exact defect
		 *  this receipt was repaired for on amended notes. */
		provenanceUnavailable?: boolean;
		/** A generation that died after the de-identified note had already left. Separate from
		 *  `provenanceState` on purpose — see the egress block below. */
		attemptedEgress?: AttemptedEgress | null;
	} = $props();

	/**
	 * `data-state` values are deliberately not `pill_state` verbatim — they
	 * name what the badge *means* (verified/supported/needs-review/none),
	 * matching the vocabulary the brief and the Playwright suite use, while
	 * `pill_state` (green/yellow/red/grey) names the *color*. One map, both
	 * directions live here so there's a single place that can drift.
	 */
	const PILL: Record<
		PillState,
		{ dataState: 'verified' | 'supported' | 'needs-review' | 'none'; label: string; color: string }
	> = {
		green: {
			dataState: 'verified',
			label: 'Every client statement checked',
			color: 'text-sage'
		},
		yellow: {
			dataState: 'supported',
			label: 'Backed in substance, not word-for-word',
			color: 'text-ochre'
		},
		red: {
			dataState: 'needs-review',
			label: "A statement couldn't be confirmed",
			color: 'text-terracotta'
		},
		grey: {
			dataState: 'none',
			label: 'This note makes no attributed claims',
			color: 'text-ink-muted'
		}
	};

	let pill = $derived(verification ? PILL[verification.pill_state] : null);

	/**
	 * The privacy line — driven by REAL provenance (what actually ran), not the
	 * picker's intent. Honest per state; grey≠green applied to the privacy axis:
	 * cloud egress is calm ochre (never the green "stayed local" treatment, never
	 * an alarm). Absent/malformed provenance → the honest pending line.
	 */
	type EgressLine = {
		state:
			| 'local'
			| 'cloud'
			| 'pending'
			| 'unavailable'
			| 'no-generation'
			| 'no-record'
			| 'attempt-no-response';
		text: string;
		color: string;
	};
	/** The line for the note's OWN provenance — the run that produced the text on screen. Split
	 *  out from the derived below so a failed post-egress attempt can be reported ALONGSIDE it
	 *  rather than instead of it; the two describe different runs. */
	function noteLine(): EgressLine {
		// `null` means the fetch has not landed. This is the ONLY state that may claim an
		// ongoing action — a terminal "Checking…" asserts something that is not happening, which
		// is what the maintainer found on every amended note in Part-C 2026-07-30.
		if (!provenanceState) {
			if (provenanceUnavailable) {
				// A read that FAILED is genuinely unknown, and it is not going to be retried — so
				// it names the absence of an answer and stops. Never "No model ran on this
				// version." (a claim nothing here supports) and never the green local line (a
				// worse one). Grey, static, no clock.
				return {
					state: 'unavailable',
					text: "Couldn't check where this note was processed.",
					color: 'text-ink-muted'
				};
			}
			return { state: 'pending', text: 'Checking where this note was processed…', color: 'text-ink-muted' };
		}
		if (provenanceState.kind === 'no-generation') {
			// Deliberately NOT resolved to "stayed on equipment you control": no processing
			// decision was ever made here, and claiming one would be a false green.
			return { state: 'no-generation', text: 'No model ran on this version.', color: 'text-ink-muted' };
		}
		if (provenanceState.kind === 'no-record') {
			// Same idiom SourcePanel uses for a note that predates its stamp: explain the gap,
			// never guess at what happened.
			return {
				state: 'no-record',
				text: "This note was drafted before this receipt existed, so there's no record of where it was processed.",
				color: 'text-ink-muted'
			};
		}
		const provenance = provenanceState.value;
		if (!provenance.egress) {
			return {
				state: 'local',
				text: 'This note stayed on equipment you control — nothing was sent anywhere.',
				color: 'text-sage'
			};
		}
		const who = providerLabel(provenance.provider);
		// `entities_redacted` is typed `number`, but a malformed/legacy provenance blob
		// (or a test double bypassing `readProvenanceState`'s own coercion) could hand this a
		// non-number at runtime — coerce defensively so this only ever falls into the
		// honest "no identifiers were found" branch, never interpolates a NaN.
		const rawN = Number(provenance.entities_redacted);
		const n = Number.isFinite(rawN) ? rawN : 0;
		const text =
			n > 0
				? `${n} identifier${n === 1 ? '' : 's'} removed, then the de-identified note was sent to ${who} to draft. Your raw notes stayed on equipment you control.`
				: `The note was sent to ${who} to draft (no identifiers were found to remove). Your raw notes stayed on equipment you control.`;
		return { state: 'cloud', text, color: 'text-ochre' };
	}

	/**
	 * The privacy line, plus — when there was one — a generation that died AFTER the
	 * de-identified note had already left.
	 *
	 * That attempt cannot be allowed to fall silent. Its material reached the provider she chose; a
	 * receipt that omitted it would leave a first-generation failure reading "No model ran on this
	 * version." and a failed cloud REgeneration of a local draft reading "nothing was sent
	 * anywhere" — both positive claims, both understating egress, which is the one direction this
	 * product must never err in. Neither may it overwrite the note's own line: `ai_draft` still
	 * holds what the last successful run produced, and re-attributing that visible text to a run
	 * that produced none of it is a different false claim, not a fix.
	 *
	 * So both are said, each about its own subject, and the line takes the calm ochre of egress —
	 * never the green "stayed local", which an attempt that left has made false.
	 *
	 * WORDING IS THE MAINTAINER'S, approved 2026-08-01, and the reasoning behind it is load-bearing
	 * (see docs/DEFERRED-WORK.md). An earlier draft — "What reached it, we can't confirm" — was
	 * rejected for implying we don't know WHAT was sent or where it went: "they'll think that all
	 * of their data was sent into the unknown and could be in anyone's hands, which isn't true and
	 * would be incredibly stressful for the user." We know exactly what was sent, the firewall ran
	 * before it left, and the ONLY unknown is whether it arrived. Keep the uncertainty scoped to
	 * that last clause if this is ever reworded.
	 */
	let egress = $derived.by((): EgressLine => {
		const base = noteLine();
		if (!attemptedEgress || !provenanceState) return base;

		const who = providerLabel(attemptedEgress.provider);
		// Same defensive coercion as the note line above: never interpolate a NaN, fall to the
		// honest "no identifiers were found" branch instead.
		const rawN = Number(attemptedEgress.entities_redacted);
		const n = Number.isFinite(rawN) ? rawN : 0;
		const attempt =
			n > 0
				? `The de-identified note was sent to ${who} with ${n} identifier${n === 1 ? '' : 's'} removed first. No answer came back, so we can't confirm it arrived.`
				: `The de-identified note was sent to ${who} (no identifiers were found to remove). No answer came back, so we can't confirm it arrived.`;

		// What survives of the note's own line. 'local' is REPHRASED rather than carried: its
		// "nothing was sent anywhere" is false once an attempt has left, and a line that
		// contradicts its own second sentence is worse than either half alone. 'no-generation' and
		// 'no-record' drop out entirely — a model did run here, so "No model ran on this version."
		// is exactly the claim being corrected.
		const lead =
			base.state === 'cloud'
				? `${base.text} `
				: base.state === 'local'
					? 'This note was drafted on equipment you control. '
					: '';
		return { state: 'attempt-no-response', text: `${lead}${attempt}`, color: 'text-ochre' };
	});

	/**
	 * `SafetyReceiptState` -> copy/color, same one-table idiom as `PILL`. Labels are
	 * the exact strings the spec + Playwright suite key off of. `total` is threaded
	 * in at render time (not baked into the label) since `reviewed`/`needs-review`
	 * both need the live count.
	 */
	const SAFETY: Record<SafetyReceiptState, { label: (total: number) => string; color: string }> = {
		none: {
			label: () => 'No safety-relevant content detected in the source.',
			color: 'text-ink-muted'
		},
		reviewed: {
			label: (total) => `${total} safety-relevant statement${total === 1 ? '' : 's'} detected — reviewed and captured.`,
			color: 'text-sage'
		},
		'needs-review': {
			label: (total) =>
				total === 1
					? '1 safety-relevant statement needs your review.'
					: `${total} safety-relevant statements need your review.`,
			color: 'text-ochre'
		},
		incomplete: {
			label: () => 'Safety scan partly unavailable — review the session manually.',
			color: 'text-ink-muted'
		},
		'not-checked': {
			label: () => "This amendment wasn't checked against the original session material.",
			color: 'text-ink-muted'
		}
	};

	let safetyLine = $derived(
		safety ? { ...SAFETY[safety.receipt_state], text: SAFETY[safety.receipt_state].label(safety.counts.total) } : null
	);

	/**
	 * `confidence` is a STRING from the backend (`quotation_verification.confidence`
	 * is `String(16)`, see `services/api/app/models.py`): exact/tolerant stages write
	 * a numeric-looking string (`"1.00"`, `"0.95"`), but the judge stage writes a
	 * categorical label (`"high"`/`"medium"`/`"low"`) or `null`. `Number.isFinite`
	 * guards the numeric case so a categorical label never coerces to `NaN`.
	 *  - numeric string  -> `{N}%`
	 *  - non-numeric, JUDGE only -> the raw label (e.g. `medium`)
	 *  - non-numeric, TOLERANT (shouldn't happen, but stay honest) -> omit
	 *  - null -> omit
	 */
	function confidenceSuffix(a: VerificationAttribution): string | null {
		if (a.confidence == null) return null;
		const n = Number(a.confidence);
		if (Number.isFinite(n)) return `${Math.round(n * 100)}%`;
		return a.stage === 'judge' ? a.confidence : null;
	}

	function methodLabel(a: VerificationAttribution): string {
		if (a.stage === 'exact') return 'EXACT';
		const stageLabel = a.stage === 'tolerant' ? 'TOLERANT' : 'JUDGE';
		const suffix = confidenceSuffix(a);
		return suffix == null ? stageLabel : `${stageLabel} · ${suffix}`;
	}

	function rowStyle(result: VerificationAttribution['result']): string {
		if (result === 'verified') return 'border-sage/40 bg-sage-soft/60';
		if (result === 'partial') return 'border-ochre/40 bg-ochre-soft/60';
		return 'border-dashed border-terracotta/40 bg-terracotta-soft/50 opacity-90';
	}

	function chipStyle(stage: VerificationAttribution['stage']): string {
		if (stage === 'exact') return 'bg-sage-soft text-sage-dark';
		if (stage === 'tolerant') return 'bg-ochre-soft text-ochre';
		return 'bg-hairline/60 text-ink-muted';
	}
</script>

<details class="group rounded-lg border border-hairline bg-paper" data-testid="trust-receipt">
	<summary
		class="flex cursor-pointer list-none items-center justify-between gap-3 px-3 py-2 select-none"
	>
		<span
			class="flex items-center gap-1.5 text-xs font-medium {egress.color}"
			data-testid="receipt-egress"
			data-state={egress.state}
		>
			{#if egress.state === 'local'}
				<Check class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
			{:else if egress.state === 'cloud' || egress.state === 'attempt-no-response'}
				<!-- The egress mark, not the unresolved one: on `attempt-no-response` material DID
				     leave, and that is the fact the icon must not mute. The text carries the rest. -->
				<CloudUpload class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
			{:else if egress.state === 'pending'}
				<Clock class="h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
			{:else}
				<CircleDashed class="h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
			{/if}
			<span>{egress.text}</span>
		</span>
		<span class="flex shrink-0 items-center gap-1 text-xs text-ink-faint">
			Trust receipt
			<ChevronDown class="h-3.5 w-3.5 transition-transform group-open:rotate-180" aria-hidden="true" />
		</span>
	</summary>

	<div class="flex flex-col gap-2 border-t border-hairline px-3 py-3">
		{#if pill}
			<p
				class="flex items-start gap-1.5 text-xs font-medium {pill.color}"
				data-testid="receipt-facts"
				data-state={pill.dataState}
			>
				{#if pill.dataState === 'verified'}
					<Check class="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
				{:else if pill.dataState === 'supported'}
					<CircleAlert class="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
				{:else if pill.dataState === 'needs-review'}
					<TriangleAlert class="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
				{:else}
					<CircleDashed class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
				{/if}
				<span>{pill.label}</span>
			</p>

			{#if verification && verification.attributions.length > 0}
				<ul class="flex flex-col gap-1.5 pl-5" data-testid="citation-ledger">
					{#each verification.attributions as attribution, i (i)}
						<li
							class="flex flex-col gap-1 rounded-md border px-2 py-1.5 text-xs {rowStyle(attribution.result)}"
							data-testid="ledger-row"
							data-result={attribution.result}
						>
							<div class="flex items-start justify-between gap-2">
								<span class="text-ink italic">&ldquo;{attribution.claim_text}&rdquo;</span>
								<span
									class="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium tracking-wide {chipStyle(
										attribution.stage
									)}"
									data-testid="ledger-method"
								>
									{methodLabel(attribution)}
								</span>
							</div>
							<span class="text-ink-faint" data-testid="ledger-source">
								{attribution.result === 'unverified' && attribution.source_ref === null
									? 'unverified — not in record'
									: attribution.source_ref}
							</span>
						</li>
					{/each}
				</ul>
			{/if}
		{:else}
			<p
				class="flex items-start gap-1.5 text-xs text-ink-muted"
				data-testid="receipt-facts"
				data-state="pending"
			>
				<Clock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
				<span>Checking your quotes against the record…</span>
			</p>
		{/if}

		{#if safetyLine && safety}
			<p
				class="flex items-start gap-1.5 text-xs font-medium {safetyLine.color}"
				data-testid="receipt-safety"
				data-state={safety.receipt_state}
			>
				{#if safety.receipt_state === 'reviewed'}
					<ShieldCheck class="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
				{:else if safety.receipt_state === 'needs-review'}
					<TriangleAlert class="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
				{:else if safety.receipt_state === 'not-checked'}
					<!-- Not a clock: the scan never ran and never will (see SafetyBanner). -->
					<CircleMinus class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
				{:else if safety.receipt_state === 'incomplete'}
					<Clock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
				{:else}
					<CircleDashed class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
				{/if}
				<span>{safetyLine.text}</span>
			</p>
		{:else}
			<p
				class="flex items-start gap-1.5 text-xs text-ink-muted"
				data-testid="receipt-safety"
				data-state="pending"
			>
				<Clock class="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
				<span>Safety-content review arrives in the next update.</span>
			</p>
		{/if}
	</div>
</details>
