<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	// M2b-1 transcript review (spec §4/§9). The therapist replays the RETAINED audio, corrects
	// the machine transcript (edits overwrite — making the source true before anything grounds
	// against it), then APPROVES (deletes the audio) or DISCARDS (deletes everything). The
	// retention state is always stated in plain words — never invisible.
	import {
		approveRecording,
		audioUrl,
		discardRecording,
		getSegments,
		patchSegment,
		type Recording,
		type Segment
	} from '$lib/api/recordings';
	import { getSource, setActivityRetention } from '$lib/api/activities';
	import { ui } from '$lib/stores/ui.svelte';

	let {
		recording,
		onchange
	}: { recording: Recording; onchange: (rec: Recording | null) => void } = $props();

	let segments = $state<Segment[]>([]);
	let loadError = $state<string | null>(null);
	let loading = $state(true);
	let editingId = $state<string | null>(null);
	let editText = $state('');
	let saveError = $state<string | null>(null);
	let approveArmed = $state(false);
	let discardArmed = $state(false);
	let actionError = $state<string | null>(null);
	let busy = $state(false);
	let fetchToken = 0;

	// Per-session override for "Session transcripts" — the narrowest of the three retention
	// levels, offered here because this screen is already where the audio decision (approve or
	// discard) is made. `GET .../source` is the only place the current override is served
	// (`ActivityOut` doesn't expose it) — see `SourceSideView.override`.
	let transcriptOverride = $state<boolean | null>(null);
	let retentionSaving = $state(false);
	let retentionError = $state('');
	// Distinct from `retentionError` (a failed SAVE, shown beside the control that already has a
	// selection): this is a failed LOAD of the current override. The fieldset that decides which
	// radio starts checked must not render at all until the load resolves — rendering it early
	// with `transcriptOverride` at its default `null` would check "Use my default" and state a
	// specific, false claim about what she actually has stored, on a control that governs
	// destruction of client material (round-2 review, Finding 1). Matches `SourcePanel`, whose
	// equivalent fieldset sits inside the same `{:else if view}` gate as the rest of the panel.
	let retentionLoaded = $state(false);
	let retentionLoadError = $state(false);
	let retentionToken = 0;

	$effect(() => {
		const recId = recording.id;
		const token = (fetchToken += 1);
		loading = true;
		loadError = null;
		getSegments(recId)
			.then((segs) => {
				if (token !== fetchToken) return;
				segments = segs;
				loading = false;
			})
			.catch(() => {
				if (token !== fetchToken) return;
				loadError = 'Could not load the transcript — try again.';
				loading = false;
			});
	});

	$effect(() => {
		const activityId = recording.activity_id;
		const token = (retentionToken += 1);
		retentionLoaded = false;
		retentionLoadError = false;
		getSource(activityId)
			.then((v) => {
				if (token !== retentionToken) return;
				transcriptOverride = v.transcript.override ?? null;
				retentionLoaded = true;
			})
			.catch(() => {
				if (token !== retentionToken) return;
				// Named, not silent: the fieldset below stays absent rather than guessing a
				// selection (see `retentionLoaded`'s comment above).
				retentionLoadError = true;
			});
	});

	/** Reuses `ProfileEditor.chooseRetention`'s shape exactly (`ProfileEditor.svelte:141-176`):
	 *  the chosen value is written into state BEFORE the await, and reverted to the SAME way
	 *  on failure. A native <input type="radio"> flips its own DOM `checked` on click
	 *  regardless of Svelte's reactivity, so a copy of the workspace settings page's
	 *  after-await revert would be a silent no-op here — Svelte's per-node `checked` cache
	 *  never registers that native flip. See ProfileEditor.svelte for the full rationale.
	 */
	async function chooseTranscriptRetention(value: boolean | null) {
		if (retentionSaving) return;
		const previous = transcriptOverride;
		retentionSaving = true;
		retentionError = '';
		transcriptOverride = value;
		try {
			await setActivityRetention(recording.activity_id, { retain_transcript: value });
		} catch {
			transcriptOverride = previous;
			retentionError = 'Could not save that — the setting is unchanged.';
		} finally {
			retentionSaving = false;
		}
	}

	function startEdit(seg: Segment) {
		editingId = seg.id;
		editText = seg.text;
		saveError = null;
	}

	async function saveEdit() {
		if (editingId === null) return;
		const id = editingId;
		try {
			const updated = await patchSegment(id, editText);
			segments = segments.map((s) => (s.id === id ? updated : s));
			editingId = null;
		} catch {
			saveError = 'Could not save the correction — try again.';
		}
	}

	async function doApprove() {
		busy = true;
		actionError = null;
		try {
			const updated = await approveRecording(recording.id);
			approveArmed = false;
			onchange(updated);
		} catch {
			actionError = 'Could not approve the transcript — try again.';
		} finally {
			busy = false;
		}
	}

	async function doDiscard() {
		busy = true;
		actionError = null;
		try {
			await discardRecording(recording.id);
			discardArmed = false;
			// This is a source-destroying act, exactly like `RecordSession.discard` — and
			// `ui.sourceRevision` is documented as covering "a recording discard". No surface
			// visibly goes stale on this path today (the client roll-up counts signed notes only,
			// and this screen lives in the compose pane), but an invariant that holds by accident
			// is one the next surface added here will break.
			ui.bumpSourceRevision();
			onchange(null);
		} catch {
			actionError = 'Could not discard the recording — try again.';
		} finally {
			busy = false;
		}
	}

	/** What the approved-state line may claim about this transcript's fate at sign.
	 *
	 * Round-3 review, Critical 1: this line used to assert, flatly, "…is deleted when you sign
	 * the note" — which is FALSE the moment she sets the override below to "Keep after signing",
	 * because sign() honors the resolved decision and the transcript (and its segments) survive.
	 * She would have been told her client's verbatim transcript was destroyed while it was in
	 * fact retained: the worst direction of error there is.
	 *
	 * The only level this screen can read is the per-SESSION override (`GET .../source` serves
	 * exactly that, and nothing about the client/workspace levels beneath it), so a claim is made
	 * ONLY where that override settles the answer. With no override — or before/without a
	 * successful load — the line says where the decision comes from instead of guessing its
	 * outcome. Grey is not green.
	 */
	function transcriptFate(): string {
		if (!retentionLoaded) {
			return 'Whether it stays after you sign follows your retention settings.';
		}
		if (transcriptOverride === true) {
			return 'You chose to keep it after you sign this note.';
		}
		if (transcriptOverride === false) {
			return 'You chose to delete it when you sign this note.';
		}
		return 'Whether it stays after you sign follows your default setting — you can change that for this note below.';
	}

	function fmtTime(ms: number): string {
		const s = Math.floor(ms / 1000);
		return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
	}
</script>

<section
	class="mt-3 flex flex-col gap-2 rounded-lg border border-hairline bg-panel p-3"
	data-testid="transcript-review"
	data-recording-status={recording.status}
>
	<h3 class="text-sm font-medium text-ink">Session transcript</h3>

	<p class="text-[11px] text-ink-faint" data-testid="retention-line">
		{#if recording.status === 'approved'}
			Audio deleted. This transcript is part of note generation. {transcriptFate()}
		{:else}
			Audio is retained on equipment you control until you approve this transcript. Nothing goes
			to the cloud.
		{/if}
	</p>

	{#if recording.status !== 'approved'}
		<!-- svelte-ignore a11y_media_has_caption — this IS the captioning step: the transcript
		     below is the captions, being reviewed against the audio. -->
		<audio controls src={audioUrl(recording.id)} data-testid="transcript-audio" class="w-full"
		></audio>
	{/if}

	<!-- OUTSIDE the `!== 'approved'` gate, deliberately (round-3 review, Critical 1). Approval
	     settles the AUDIO decision only; transcript retention is resolved at SIGN. Gating this
	     fieldset on approval hid the control for the entire window between approving and signing
	     — exactly when she is reading the generated note and most likely to reconsider — leaving
	     the per-session transcript override unreachable anywhere in the product (SourcePanel
	     carries only the therapist-source override), while /about promises "an override for a
	     single session". This component is mounted only on the capture screen of a DRAFT, so
	     "until approved" is the wrong bound and "until signed" is the right one. -->
	{#if retentionLoadError}
		<p class="text-xs text-terracotta" role="alert" data-testid="transcript-retention-load-error">
			Couldn't load your current setting for this transcript — try again.
		</p>
	{:else if retentionLoaded}
		<fieldset
			class="flex flex-col gap-1.5 rounded-lg border border-hairline px-3 py-2.5 disabled:opacity-50"
			data-testid="transcript-retention"
			disabled={retentionSaving}
			aria-describedby="transcript-retention-hint"
		>
			<legend class="text-xs font-medium text-ink">Session transcripts</legend>
			<span id="transcript-retention-hint" class="text-xs text-ink-faint">
				Whether this transcript stays after you sign — for this note only.
			</span>
			{#if retentionError}
				<p class="text-xs text-terracotta" role="alert" data-testid="transcript-retention-error">
					{retentionError}
				</p>
			{/if}
			<div class="flex flex-col gap-1">
				<label class="flex items-center gap-2 text-xs text-ink-muted">
					<input
						type="radio"
						name="transcript-retention"
						class="h-3.5 w-3.5 accent-sage-dark"
						data-testid="transcript-retention-inherit"
						checked={transcriptOverride === null}
						onchange={() => chooseTranscriptRetention(null)}
					/>
					Use my default
				</label>
				<label class="flex items-center gap-2 text-xs text-ink-muted">
					<input
						type="radio"
						name="transcript-retention"
						class="h-3.5 w-3.5 accent-sage-dark"
						data-testid="transcript-retention-keep"
						checked={transcriptOverride === true}
						onchange={() => chooseTranscriptRetention(true)}
					/>
					Keep after signing
				</label>
				<label class="flex items-center gap-2 text-xs text-ink-muted">
					<input
						type="radio"
						name="transcript-retention"
						class="h-3.5 w-3.5 accent-sage-dark"
						data-testid="transcript-retention-delete"
						checked={transcriptOverride === false}
						onchange={() => chooseTranscriptRetention(false)}
					/>
					Delete when I sign
				</label>
			</div>
		</fieldset>
	{/if}

	{#if loading}
		<p class="text-xs text-ink-muted">Loading transcript…</p>
	{:else if loadError}
		<p class="text-xs text-terracotta" data-testid="transcript-error">{loadError}</p>
	{:else if segments.length === 0}
		<p class="text-xs text-ink-muted" data-testid="transcript-empty">
			No speech was detected in this recording.
		</p>
	{:else}
		<ul class="flex max-h-72 flex-col gap-1 overflow-y-auto">
			{#each segments as seg (seg.id)}
				<li
					class="group flex items-start gap-2 rounded px-1 py-0.5 text-xs text-ink-muted"
					data-testid="transcript-segment"
				>
					<span class="shrink-0 pt-0.5 font-mono text-[10px] text-ink-faint"
						>{fmtTime(seg.start_ms)}</span
					>
					{#if editingId === seg.id}
						<div class="flex min-w-0 flex-1 flex-col gap-1">
							<textarea
								bind:value={editText}
								data-testid="segment-editor"
								rows="2"
								class="w-full rounded border border-hairline bg-paper px-1.5 py-1 text-xs"
							></textarea>
							<div class="flex gap-2">
								<button
									type="button"
									data-testid="segment-save"
									onclick={saveEdit}
									class="rounded border border-hairline bg-panel px-1.5 py-0.5 text-[11px] hover:bg-paper"
									>Save</button
								>
								<button
									type="button"
									data-testid="segment-cancel"
									onclick={() => (editingId = null)}
									class="rounded px-1.5 py-0.5 text-[11px] text-ink-faint hover:text-ink"
									>Cancel</button
								>
							</div>
							{#if saveError}
								<p class="text-[11px] text-terracotta">{saveError}</p>
							{/if}
						</div>
					{:else}
						<span class="min-w-0 flex-1">
							{seg.text}
							{#if seg.edited}
								<span class="ml-1 text-[10px] text-sage" data-testid="segment-edited"
									>corrected by you</span
								>
							{/if}
						</span>
						<button
							type="button"
							data-testid="segment-edit"
							onclick={() => startEdit(seg)}
							class="invisible shrink-0 text-[11px] text-ink-faint hover:text-ink group-hover:visible"
							>Edit</button
						>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}

	<div class="flex items-center gap-2 border-t border-hairline pt-2">
		{#if recording.status === 'ready_for_review'}
			{#if approveArmed}
				<button
					type="button"
					data-testid="approve-confirm"
					onclick={doApprove}
					disabled={busy}
					class="rounded-md bg-sage px-2 py-1 text-xs text-white disabled:opacity-60"
					>Yes — approve and delete the audio</button
				>
				<button
					type="button"
					onclick={() => (approveArmed = false)}
					class="text-xs text-ink-faint hover:text-ink">Keep reviewing</button
				>
			{:else}
				<button
					type="button"
					data-testid="approve-transcript"
					onclick={() => (approveArmed = true)}
					disabled={busy}
					class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink hover:bg-paper disabled:opacity-60"
					>Approve transcript</button
				>
			{/if}
		{/if}
		{#if discardArmed}
			<button
				type="button"
				data-testid="discard-confirm"
				onclick={doDiscard}
				disabled={busy}
				class="rounded-md border border-terracotta px-2 py-1 text-xs text-terracotta disabled:opacity-60"
				>Yes — delete recording and transcript</button
			>
			<button
				type="button"
				onclick={() => (discardArmed = false)}
				class="text-xs text-ink-faint hover:text-ink">Keep it</button
			>
		{:else}
			<button
				type="button"
				data-testid="discard-recording"
				onclick={() => (discardArmed = true)}
				disabled={busy}
				class="text-xs text-ink-faint hover:text-terracotta">Discard</button
			>
		{/if}
	</div>
	{#if actionError}
		<p class="text-xs text-terracotta" data-testid="review-action-error">{actionError}</p>
	{/if}
</section>
