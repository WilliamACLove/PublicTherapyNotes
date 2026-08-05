<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * The safety banner (P0-2, FR-SAFE) — a prominent block above the note, distinct from
	 * `TrustReceipt`'s collapsed pill below it. Where the trust receipt is a routine,
	 * click-to-expand fact check, this is the Sign gate's visible justification: it only
	 * renders at all when there is something the clinician still needs to look at, and it
	 * disappears from view for the same reason `TrustReceipt`'s pill never does — the
	 * receipt is *always* relevant context, this banner is only relevant when action is
	 * outstanding (`visible` below).
	 *
	 * Four honest states (never a bare "safe"/"unsafe" verdict — FR-SAFE-6, this is
	 * detection surfacing, not diagnosis):
	 *  - **needs-review**: one or more detections are unacknowledged. Calm-serious ochre
	 *    chrome (not terracotta) — terracotta is spent sparingly, only on the one status
	 *    chip that most needs eyes ("not in your note").
	 *  - **reviewed**: everything the scan found has been acknowledged. Chrome shifts to
	 *    sage, mirroring `TrustReceipt`'s "resolved" vocabulary — the banner stays visible
	 *    (it's the record of what was reviewed) but stops asking for anything.
	 *  - **incomplete**: the scan itself didn't finish (local model unavailable *and* the
	 *    deterministic lexicon floor found nothing) — muted/neutral chrome, matching
	 *    `TrustReceipt`'s existing "grey ≠ green" idiom for "not verified" rather than
	 *    quietly implying "nothing here."
	 *  - **not-checked** (retention slice 1 fix-round): `amend` had no source text to scan
	 *    (`scan_status === "not_run"`, `app/safety_view.py::safety_receipt_state`) — the
	 *    lexicon floor never ran at all, a different fact from `incomplete`'s "ran and
	 *    found nothing." Muted/neutral chrome like `incomplete`, but its OWN copy: it must
	 *    never claim a scan happened, and must never claim *why* the source was missing
	 *    (deleted vs. kept-but-not-joined vs. never captured — `amend` cannot tell).
	 *
	 * The review-acknowledge affordance below is driven by `safety.scan_incomplete`
	 * (server-computed, `app/safety_view.py::assemble_safety`), NOT by `receipt_state ===
	 * 'incomplete'`: when the model pass fails but the deterministic lexicon floor still
	 * caught a detection, `receipt_state` resolves off the rows (`needs-review`/`reviewed`),
	 * which would otherwise mask the fact that the scan itself never finished — exactly the
	 * dead-end a whole-branch review flagged (the sign endpoint's 409 check is independent
	 * of `receipt_state` too). `reviewAcknowledged` is still accepted as a prop purely for
	 * optimistic same-click feedback before the post-acknowledge refetch lands; the actual
	 * gate this component's caller (`NoteView`) uses to block Sign keys on the server's
	 * `scan_incomplete`, not this local bit.
	 */
	import { Check, ClipboardCheck, HeartHandshake, ShieldCheck, Clock, CircleMinus, TriangleAlert, Loader } from '@lucide/svelte';
	import type { SafetyCategory, SafetyView } from '$lib/api/activities';

	let {
		safety = null,
		reviewAcknowledged = false,
		readonly = false,
		onAcknowledgeDetection,
		onAcknowledgeReview,
		onReportOverCall
	}: {
		safety?: SafetyView | null;
		reviewAcknowledged?: boolean;
		/**
		 * True on a superseded (amended-away, read-only historical) note — see `NoteView`'s
		 * `superseded` derivation. Hides the interactive acknowledge / over-call /
		 * review-acknowledge CONTROLS only; detection content, category labels, and
		 * status text still render in full (P0-2 — safety content is never dropped).
		 */
		readonly?: boolean;
		onAcknowledgeDetection: (detectionId: string) => Promise<void>;
		onAcknowledgeReview: () => Promise<void>;
		onReportOverCall: (detectionId: string) => Promise<void>;
	} = $props();

	// Plain-language labels only — deliberately NOT a severity scale (FR-SAFE-6). Same idiom
	// as `TrustReceipt`'s `PILL` map: one lookup table, no per-category color/weight, so the
	// UI never editorializes about which category is "worse."
	const CATEGORY_LABELS: Record<SafetyCategory, string> = {
		suicidal_ideation: 'Suicidal ideation',
		homicidal_ideation: 'Homicidal ideation',
		self_harm: 'Self-harm',
		plan_means_intent: 'Plan, means, or intent',
		abuse_disclosure: 'Abuse disclosure',
		risk_to_others: 'Risk to others'
	};

	function categoryLabel(category: SafetyCategory): string {
		return CATEGORY_LABELS[category] ?? category;
	}

	// `scan_incomplete` is checked independently of `receipt_state` here: the lexicon floor
	// can still catch detections while the model pass failed, in which case
	// `receipt_state` reads `needs-review`/`reviewed` (never bare `incomplete`) even though
	// the scan itself didn't finish — the banner (and the review-acknowledge affordance
	// below) must stay visible on that fact alone, not on `receipt_state`.
	//
	// `receipt_state === 'not-checked'` is also checked explicitly: unlike `incomplete`, it
	// never sets `scan_incomplete` (amend's Sign gate never blocks on it — D6, `amend` is
	// never blocked), so without this clause the banner would silently disappear for an
	// amendment whose lexicon floor never ran — visually identical to a clean scan.
	let visible = $derived(
		safety != null &&
			(safety.detections.length > 0 || safety.scan_incomplete || safety.receipt_state === 'not-checked')
	);

	function containerTone(state: SafetyView['receipt_state']): string {
		if (state === 'needs-review') return 'border-ochre/30 border-l-ochre bg-ochre-soft/30';
		if (state === 'reviewed') return 'border-sage/25 border-l-sage bg-sage-soft/40';
		return 'border-hairline border-l-ink-faint bg-panel'; // incomplete, not-checked
	}

	function titleTone(state: SafetyView['receipt_state']): string {
		if (state === 'needs-review') return 'text-ochre';
		if (state === 'reviewed') return 'text-sage-dark';
		return 'text-ink-muted'; // incomplete, not-checked
	}

	function title(state: SafetyView['receipt_state']): string {
		if (state === 'needs-review') return 'Safety-related content to review';
		if (state === 'reviewed') return 'Safety content reviewed';
		if (state === 'not-checked') return "This amendment wasn't checked for safety-related content";
		return "Safety scan didn't finish"; // incomplete
	}

	function subtitle(state: SafetyView['receipt_state']): string {
		if (state === 'needs-review') {
			return "The session transcript includes statements this app flags for clinical safety review — not a diagnosis, just what to double-check before signing.";
		}
		if (state === 'reviewed') {
			return "You've reviewed everything the safety scan found in this session.";
		}
		if (state === 'not-checked') {
			return "The safety scan didn't run when this amendment was created — review it yourself before signing.";
		}
		return 'Safety scan partly unavailable — review the session manually before signing.'; // incomplete
	}

	function statusChipTone(inNote: boolean): string {
		return inNote ? 'bg-sage-soft text-sage-dark' : 'bg-terracotta-soft text-terracotta';
	}

	let busyDetectionId = $state<string | null>(null);
	let rowErrors = $state<Record<string, string>>({});

	// Over-call is a separate, additional signal (D2 hard rule) — it never gates on
	// `acknowledged` and never touches the acknowledge/sign flow. This is purely local UI
	// feedback (a quiet "reported" badge) so a therapist doesn't re-click; the detection still
	// shows its own acknowledge button/badge above regardless of this state.
	let overCalled = $state<Record<string, boolean>>({});
	async function handleOverCall(detectionId: string) {
		try {
			await onReportOverCall(detectionId);
			overCalled = { ...overCalled, [detectionId]: true };
		} catch {
			/* non-blocking feedback; a failed report is not a safety event */
		}
	}

	async function handleAcknowledge(detectionId: string) {
		if (busyDetectionId) return;
		busyDetectionId = detectionId;
		try {
			await onAcknowledgeDetection(detectionId);
			const { [detectionId]: _drop, ...rest } = rowErrors;
			rowErrors = rest;
		} catch (err) {
			rowErrors = {
				...rowErrors,
				[detectionId]: err instanceof Error ? err.message : "Couldn't save that."
			};
		} finally {
			busyDetectionId = null;
		}
	}

	let reviewBusy = $state(false);
	let reviewError = $state<string | null>(null);

	async function handleAcknowledgeReview() {
		if (reviewBusy) return;
		reviewBusy = true;
		try {
			await onAcknowledgeReview();
			reviewError = null;
		} catch (err) {
			reviewError = err instanceof Error ? err.message : "Couldn't save that.";
		} finally {
			reviewBusy = false;
		}
	}
</script>

{#if visible && safety}
	<section
		class="flex flex-col gap-3 rounded-xl border border-l-4 px-4 py-4 {containerTone(safety.receipt_state)}"
		data-testid="safety-banner"
		data-state={safety.receipt_state}
		data-readonly={readonly}
	>
		<div class="flex items-start gap-2.5">
			{#if safety.receipt_state === 'needs-review'}
				<HeartHandshake class="mt-0.5 h-4.5 w-4.5 shrink-0 text-ochre" aria-hidden="true" />
			{:else if safety.receipt_state === 'reviewed'}
				<ShieldCheck class="mt-0.5 h-4.5 w-4.5 shrink-0 text-sage" aria-hidden="true" />
			{:else if safety.receipt_state === 'not-checked'}
				<!-- NOT a clock: nothing is pending. The lexicon floor never ran for this
				     amendment and never will, so an hourglass would promise a scan that
				     isn't coming. `incomplete` keeps the clock — that one can be retried. -->
				<CircleMinus class="mt-0.5 h-4.5 w-4.5 shrink-0 text-ink-faint" aria-hidden="true" />
			{:else}
				<Clock class="mt-0.5 h-4.5 w-4.5 shrink-0 text-ink-faint" aria-hidden="true" />
			{/if}
			<div class="flex flex-col gap-0.5">
				<h2 class="font-display text-sm font-semibold {titleTone(safety.receipt_state)}">
					{title(safety.receipt_state)}
				</h2>
				<p class="text-xs text-ink-muted">{subtitle(safety.receipt_state)}</p>
			</div>
		</div>

		{#if safety.detections.length > 0}
			<ul class="flex flex-col gap-2" data-testid="safety-detection-list">
				{#each safety.detections as detection (detection.id)}
					<li
						class="flex flex-col gap-2 rounded-lg border border-hairline bg-paper px-3 py-2.5"
						data-testid="safety-detection-row"
						data-acknowledged={detection.acknowledged}
						data-in-note={detection.in_note}
					>
						<div class="flex items-start justify-between gap-2">
							<span
								class="rounded bg-hairline/60 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ink-muted uppercase"
								data-testid="safety-category"
							>
								{categoryLabel(detection.category)}
							</span>
							<span
								class="flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium {statusChipTone(
									detection.in_note
								)}"
								data-testid="safety-status-chip"
								data-in-note={detection.in_note}
							>
								{#if detection.in_note}
									<Check class="h-3 w-3" aria-hidden="true" />
									in your note
								{:else}
									<TriangleAlert class="h-3 w-3" aria-hidden="true" />
									not in your note — include?
								{/if}
							</span>
						</div>

						<p
							class="border-l-2 border-hairline pl-2.5 font-display text-sm leading-snug text-ink italic"
							data-testid="safety-span-text"
						>
							&ldquo;{detection.span_text}&rdquo;
						</p>

						{#if detection.acknowledged}
							<span
								class="flex w-fit items-center gap-1 text-xs font-medium text-sage"
								data-testid="safety-acknowledged-badge"
							>
								<Check class="h-3 w-3" aria-hidden="true" />
								Reviewed and captured
							</span>
						{:else if !readonly}
							<button
								type="button"
								disabled={busyDetectionId === detection.id}
								onclick={() => handleAcknowledge(detection.id)}
								class="flex w-fit items-center gap-1.5 rounded-md border border-hairline bg-panel px-3 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:border-sage hover:text-sage disabled:opacity-60"
								data-testid="safety-acknowledge-button"
							>
								{#if busyDetectionId === detection.id}
									<Loader class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
									Saving…
								{:else}
									<ClipboardCheck class="h-3.5 w-3.5" aria-hidden="true" />
									I've reviewed and captured this
								{/if}
							</button>
							{#if rowErrors[detection.id]}
								<p class="flex items-center gap-1 text-xs text-terracotta" data-testid="safety-acknowledge-error">
									<TriangleAlert class="h-3 w-3" aria-hidden="true" />
									{rowErrors[detection.id]}
								</p>
							{/if}
						{/if}

						<!--
							Over-call (D2 hard rule): a separate, additional signal that rides alongside
							acknowledge — it deliberately does NOT gate on `detection.acknowledged` (this
							block sits outside the `{#if detection.acknowledged}` above, not nested inside
							it), so the detection's own acknowledge button/badge is unaffected either way.
							A therapist can flag a concern as over-called before or after acknowledging it;
							this must never let flagging one stand in for actually reviewing it.
						-->
						{#if overCalled[detection.id]}
							<span class="w-fit text-[11px] text-ink-faint" data-testid="safety-overcalled-badge">
								Reported as over-called — thanks; this helps tune the scan.
							</span>
						{:else if !readonly}
							<button
								type="button"
								onclick={() => handleOverCall(detection.id)}
								class="w-fit text-[11px] text-ink-faint underline decoration-dotted hover:text-ink-muted"
								data-testid="safety-overcall-button"
							>
								Not a real concern?
							</button>
						{/if}
					</li>
				{/each}
			</ul>
		{/if}

		{#if safety.scan_incomplete}
			<div class="flex flex-col gap-2">
				{#if reviewAcknowledged}
					<span
						class="flex w-fit items-center gap-1 text-xs font-medium text-sage"
						data-testid="safety-review-acknowledged-badge"
					>
						<Check class="h-3 w-3" aria-hidden="true" />
						Manual review recorded
					</span>
				{:else if !readonly}
					<button
						type="button"
						disabled={reviewBusy}
						onclick={handleAcknowledgeReview}
						class="flex w-fit items-center gap-1.5 rounded-md border border-hairline bg-panel px-3 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:border-sage hover:text-sage disabled:opacity-60"
						data-testid="safety-acknowledge-review-button"
					>
						{#if reviewBusy}
							<Loader class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
							Saving…
						{:else}
							<ClipboardCheck class="h-3.5 w-3.5" aria-hidden="true" />
							I've reviewed this session manually
						{/if}
					</button>
					{#if reviewError}
						<p class="flex items-center gap-1 text-xs text-terracotta" data-testid="safety-review-error">
							<TriangleAlert class="h-3 w-3" aria-hidden="true" />
							{reviewError}
						</p>
					{/if}
				{/if}
			</div>
		{/if}
	</section>
{/if}
