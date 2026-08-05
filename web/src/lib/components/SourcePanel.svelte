<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Opt-in, collapsed-by-default "Source material" panel — the receipt for the retention
	 * choice slice 1 shipped as a control.
	 *
	 * Two rules govern every string here:
	 *  - PRESENCE is fact, the STAMP is reason. `present` says what is here; `outcome` only
	 *    ever explains an absence. An unstamped note (`outcome === null`) makes NO claim.
	 *  - SCOPE is a property of each source, shown in every state, not a warning bolted onto
	 *    the dangerous one. Therapist material is duplicated onto every amendment row, so
	 *    deleting it spans the chain; a recording belongs to the version that made it. The two
	 *    behave OPPOSITELY on an amendment and the panel has to say so on its face.
	 */
	import { untrack } from 'svelte';
	import { ChevronDown, ChevronRight } from '@lucide/svelte';
	import {
		deleteSource,
		getSource,
		setActivityRetention,
		type SourceSide,
		type SourceView
	} from '$lib/api/activities';
	import { ui } from '$lib/stores/ui.svelte';

	let {
		activityId,
		status,
		transcriptDerived = false
	}: { activityId: string; status: string; transcriptDerived?: boolean } = $props();

	/** The amend cost of the retention choice, which is NOT the same on every note.
	 *
	 *  `amend_checkable` (api/app/retention.py) is `has_therapist_text AND NOT transcript_derived`,
	 *  so on a recorded session keeping her own notes does not buy the check — amend never joins a
	 *  session transcript into its verification corpus, kept or not. The unconditional promise this
	 *  paragraph used to make was therefore false on exactly the notes where she is most likely to
	 *  keep her capture *specifically so* a later amendment could be checked, and the marker shipped
	 *  alongside it would then contradict it in so many words.
	 *
	 *  States the consequence, never the cause: `amend_checkable` is false for several different
	 *  reasons, so naming one would be false for the others. Same register as the shipped notice —
	 *  no alarm, nothing has gone wrong.
	 *
	 *  Both strings live on ONE source line each. Svelte does not collapse a string wrapped across
	 *  source lines; it emits the literal newline and tabs into the DOM text node, and the `>text<`
	 *  trim syntax only relocates them. The covering tests assert full-string equality, which is
	 *  what makes that a test failure rather than a silently ragged sentence. */
	const amendCostCopy = $derived(
		transcriptDerived
			? "Keeping this won't let a later amendment be checked against the material this note was written from — amendments still work, just unchecked, and the note says so."
			: 'Keeping this lets a later amendment be checked against what you originally wrote — without it, amendments still work, just unchecked, and the note says so.'
	);

	let open = $state(false);
	let view = $state<SourceView | null>(null);
	let loading = $state(false);
	let error = $state(false);
	let bodyOpen = $state<Record<string, boolean>>({});

	// Per-session override for "My own notes" — the narrowest of the three retention levels,
	// offered here because the panel IS the moment she is looking at her own capture. Only
	// this source carries the override control: the transcript's equivalent lives on
	// TranscriptReview, which is already the screen where the audio decision gets made.
	let retentionSaving = $state(false);
	let retentionError = $state('');

	// Which source (if any) is mid-confirmation. Only one at a time — clicking a second
	// delete button before resolving the first just re-targets the confirmation.
	let confirming = $state<'therapist_source' | 'transcript' | null>(null);
	let deleting = $state(false);
	let deleteError = $state(false);

	const SOURCES = [
		{ key: 'therapist_source' as const, label: 'My own notes' },
		{ key: 'transcript' as const, label: 'Session transcripts' }
	];

	/** Which (activity, source-state) the cached `view` belongs to. Both halves matter:
	 *  `activityId` because NoteView mutates its `id` in place on amend while this component
	 *  stays mounted (NoteView.svelte:459, rendered at :844 with no `{#key}`) — without it the
	 *  panel shows the PREVIOUS version's source state under the new one; `sourceRevision`
	 *  because signing, deleting and discarding all change what the server would return. */
	let loadedFor = $state<string | null>(null);
	/** Monotonic fetch id — a response that is not the newest is discarded, so a slow read for
	 *  one activity or revision can never overwrite a fresher one. */
	let fetchSeq = 0;

	const token = $derived(`${activityId}:${ui.sourceRevision}`);

	async function load() {
		const mine = ++fetchSeq;
		const want = token;
		loading = true;
		error = false;
		try {
			const next = await getSource(activityId);
			if (mine !== fetchSeq) return; // superseded by a newer activity or revision
			view = next;
			loadedFor = want;
		} catch {
			if (mine !== fetchSeq) return;
			error = true;
		} finally {
			if (mine === fetchSeq) loading = false;
		}
	}

	/** Invalidate when the subject or the source state changes. Only `activityId` and
	 *  `ui.sourceRevision` are tracked (untrack around the rest) — `open` is driven by `toggle`,
	 *  and re-running this on every local state change would defeat the opt-in.
	 *
	 *  Closed: DROP the cache and stop. `getSource` returns the capture text and the transcript,
	 *  so re-reading a panel she has not opened would turn an opt-in PHI read into an automatic
	 *  one on every note. The next expand re-reads. */
	$effect(() => {
		void activityId;
		void ui.sourceRevision;
		untrack(() => {
			if (loadedFor === token) return;
			// Invalidate any read already in flight, so a response that started before this
			// change can never repopulate the cache being dropped here (nor stamp `loadedFor`
			// with its now-stale token). `loading` is cleared with it: the superseded read's own
			// `finally` is gated on `mine === fetchSeq` and will no longer fire, and a stranded
			// `loading` would block the next expand's re-read (see `toggle`'s `!loading`).
			++fetchSeq;
			loading = false;
			view = null;
			error = false;
			confirming = null; // a confirmation dialog for a payload we no longer hold
			bodyOpen = {}; // the View gate belongs to the payload we just dropped, not the next one
			// Both error strings describe the payload just dropped — "Couldn't delete that.
			// Nothing was removed" sitting beside a freshly re-read panel reports on an act that
			// is no longer what the panel is showing.
			deleteError = false;
			retentionError = '';
			if (open) void load();
		});
	});

	async function toggle() {
		open = !open;
		if (open && loadedFor !== token && !loading) await load();
	}

	/** Reuses `ProfileEditor.chooseRetention`'s shape exactly (`ProfileEditor.svelte:141-176`):
	 *  the chosen value is written into state BEFORE the await, and reverted to the SAME way
	 *  on failure. A native <input type="radio"> flips its own DOM `checked` on click
	 *  regardless of Svelte's reactivity, so a copy of the workspace settings page's
	 *  after-await revert would be a silent no-op here — Svelte's per-node `checked` cache
	 *  never registers that native flip, so "reverting" to a value it never wrote in the first
	 *  place changes nothing, and the radio keeps showing a choice that never saved, right next
	 *  to an error saying it didn't. See ProfileEditor.svelte for the full rationale.
	 */
	async function chooseRetention(value: boolean | null) {
		if (!view || retentionSaving) return;
		// `?? null` guards a mocked/cached view whose `override` key is absent rather than
		// explicitly `null` — the real API always sends one or the other, never undefined.
		const previous = view.therapist_source.override ?? null;
		retentionSaving = true;
		retentionError = '';
		view = { ...view, therapist_source: { ...view.therapist_source, override: value } };
		try {
			await setActivityRetention(activityId, { retain_therapist_source: value });
		} catch {
			view = { ...view, therapist_source: { ...view.therapist_source, override: previous } };
			retentionError = 'Could not save that — the setting is unchanged.';
		} finally {
			retentionSaving = false;
		}
	}

	function onDate(iso: string | null): string {
		if (!iso) return '';
		return new Date(iso).toLocaleDateString('en-GB', {
			day: 'numeric',
			month: 'short',
			year: 'numeric'
		});
	}

	/** The states. Each returns a distinct sentence — blurring any two of them is the failure this
	 *  panel exists to prevent. */
	function stateCopy(key: string, s: SourceSide): string {
		if (s.present) {
			// On a draft NOTHING has been decided — the decision happens at sign — so "Kept"
			// borrows post-sign outcome vocabulary for a state that has no outcome yet. Same
			// family as the fixed defect where a draft claimed it was "signed before this panel
			// existed": the panel reaching for signed-note language on a draft.
			//
			// One sentence serves both sources deliberately. Pointing each row at its own
			// control ("...is set below") would be FALSE for the transcript: the fieldset below
			// is therapist-source only, and a transcript's per-session choice is made on
			// TranscriptReview.
			return status === 'draft'
				? 'Here on equipment you control. Whether this stays is settled when you sign.'
				: 'Kept on equipment you control.';
		}
		switch (s.outcome) {
			case 'purged_at_sign':
				// Round-3 review, Important 3: "You chose" is only true where she actually chose.
				// One shared string served both sources, and the WORKSPACE DEFAULT for a transcript
				// is delete (models.py) — so a therapist who never opened Settings was told she
				// chose not to keep her client's verbatim transcript. `override === false` is the
				// one signal this panel has that the choice was hers at this level; with anything
				// else the sentence names the event and its date and attributes nothing. (A
				// client- or workspace-level choice she DID make also lands in the neutral form:
				// under-crediting a real choice is honest, inventing one is not.)
				return s.override === false
					? `You chose not to keep this. It was deleted when you signed, on ${onDate(s.at)}.`
					: `Not kept: this was deleted when you signed, on ${onDate(s.at)}.`;
			case 'deleted_on_demand':
				return `You deleted this on ${onDate(s.at)}.`;
			case 'discarded_at_review':
				return `You discarded this recording on ${onDate(s.at)}, before signing the note.`;
			case 'never_existed':
				return key === 'transcript'
					? 'This note has no recording.'
					: 'Nothing was typed or dictated for this note.';
			default:
				// Round-3 review, Important 1: nothing stamps before sign, so this branch fires on
				// EVERY draft — a typed draft under "Session transcripts", a recorded draft under
				// "My own notes" — and told her the note she is composing right now "was signed
				// before this panel existed". The legacy-note sentence belongs only to rows that
				// really were signed.
				if (status === 'draft') {
					return key === 'transcript'
						? 'No recording on this note yet. What happens to it is decided when you sign.'
						: 'Nothing typed or dictated on this note yet. What happens to it is decided when you sign.';
				}
				return 'This note was signed before this panel existed, so there is no record of whether the material was kept and later deleted, or never captured.';
		}
	}

	/** Scope, shown only when it has a consequence — i.e. once the note has been amended. */
	function scopeCopy(s: SourceSide, length: number): string {
		if (length < 2) return '';
		if (s.scope === 'chain') {
			// Round-3 review, Important 2: this sentence used to be unconditional, so one line
			// after a successful delete the panel read "You deleted this on 30 Jul 2026." followed
			// by "One copy sits on each of the 3 versions of this note" — present tense, asserting
			// three copies that no longer exist. Scope still appears in every state (it is a
			// property of the source, not a warning bolted onto the dangerous case), but an
			// absence has to be described as an absence.
			return s.present
				? `One copy sits on each of the ${length} versions of this note — anything you delete here is deleted from all ${length}.`
				: `No version of this note holds it — when this material exists it sits on all ${length} versions at once, and deleting it covers every one of them.`;
		}
		if (s.present) return 'This recording belongs to this version alone.';
		if (s.held_by_versions.length > 0) {
			const list = s.held_by_versions.join(', ');
			const plural = s.held_by_versions.length > 1;
			return `Version${plural ? 's' : ''} ${list} hold${plural ? '' : 's'} the recording for this note, and nothing you do here affects ${plural ? 'them' : 'it'}.`;
		}
		return 'A recording belongs to the version that made it, not to the whole note.';
	}

	/** The blast radius, stated before anything is destroyed, from the same server-computed
	 *  chain the panel displays — never a count assembled in the browser. */
	function confirmCopy(key: 'therapist_source' | 'transcript'): string {
		const length = view?.chain.length ?? 1;
		if (key === 'therapist_source') {
			const span =
				length > 1
					? `my own notes for this note and its ${length - 1} amendment${length > 2 ? 's' : ''}`
					: 'my own notes for this note';
			// The amend cost belongs ONLY here: amend never joins a transcript into its
			// verification corpus, so claiming it on the transcript control would be false.
			const draftNote =
				status === 'draft'
					? ' The note you have drafted stays — this deletes what you wrote, not the note.'
					: '';
			return `Delete ${span}? This can't be undone. If you amend this note later, it can't be checked against what you originally wrote — amendments still work, they're just unchecked, and the note says so.${draftNote}`;
		}
		// "recording and transcript" read as though the audio were still here to destroy; it was
		// deleted at approval, and overstating what a delete reaches is the same class of false
		// claim as understating it (round-3 review, Minor 12).
		return "Delete this note's transcript? The audio was already deleted when you approved it. This can't be undone.";
	}

	function startDelete(key: 'therapist_source' | 'transcript') {
		// Belt-and-suspenders with the `disabled` attribute on the initiating links below: even
		// if something dispatches a click while a delete is already in flight, this still can't
		// retarget the dialog mid-request.
		if (deleting) return;
		confirming = key;
		deleteError = false;
	}

	function cancelDelete() {
		confirming = null;
		deleteError = false;
	}

	/** Names what a delete button destroys, for assistive tech — otherwise two buttons
	 *  both just say "Delete" with nothing to tell them apart. */
	function deleteLabel(key: 'therapist_source' | 'transcript'): string {
		return key === 'therapist_source' ? 'Delete my own notes' : 'Delete session transcripts';
	}

	async function confirmDelete() {
		if (!confirming) return;
		// Captured up front: `confirming` must not be trusted again once we're back from an
		// `await` — with retargeting blocked by `deleting` this can't actually change mid-flight
		// today, but the whole point of a receipt is not depending on "can't actually happen".
		// A resolved/rejected request may only ever touch the dialog it belongs to.
		const key = confirming;
		deleting = true;
		deleteError = false;
		try {
			await deleteSource(activityId, key);
			// The bump re-reads this panel through the invalidation effect above — the server is
			// the authority on what survived, and the stamp it wrote is what the panel must
			// render — and every other surface showing this material at the same time. Named to
			// THIS activity so CaptureForm's preserved-capture clear (a narrower reader of this
			// same signal) only fires for a delete that concerns the note it's holding.
			ui.bumpSourceRevision(activityId);
			if (confirming === key) confirming = null;
		} catch {
			if (confirming === key) deleteError = true;
		} finally {
			deleting = false;
		}
	}
</script>

<div class="mt-3 rounded-xl border border-hairline bg-panel" data-testid="source-panel">
	<button
		type="button"
		class="flex w-full items-center gap-1.5 px-4 py-2.5 text-left text-xs font-medium tracking-wide text-ink-muted uppercase"
		data-testid="source-panel-toggle"
		aria-expanded={open}
		aria-controls={`source-panel-panel-${activityId}`}
		onclick={toggle}
	>
		{#if open}<ChevronDown class="h-3.5 w-3.5" aria-hidden="true" />{:else}<ChevronRight
				class="h-3.5 w-3.5"
				aria-hidden="true"
			/>{/if}
		Source material — what this note was written from
	</button>

	<div
		id={`source-panel-panel-${activityId}`}
		class={open ? 'border-t border-hairline px-4 py-3 text-sm' : ''}
	>
		{#if open}
			{#if loading}
				<p class="text-ink-faint">Loading…</p>
			{:else if error}
				<p class="text-terracotta" data-testid="source-panel-error">
					Couldn't load the source material.
				</p>
			{:else if view}
				{#if view.chain.length > 1}
					<p class="mb-2 text-xs font-medium tracking-wide text-ink-faint uppercase">
						version {view.chain.position} of {view.chain.length}
					</p>
				{/if}
				<div class="flex flex-col gap-3">
					{#each SOURCES as { key, label } (key)}
						{@render sideView(key, label, view[key], view.chain.length)}
					{/each}
				</div>
				<!-- Hidden once there is nothing left to decide: material gone AND a stamp naming
				     the destruction. NOT on absence alone — a draft where she has simply not typed
				     anything yet must keep the control, since it governs what she is about to
				     write. A control over material that is already gone is the same false
				     affordance as a delete button that dead-ends in a 409. -->
				{#if status === 'draft' && !(view.therapist_source.outcome && !view.therapist_source.present)}
					<fieldset
						class="mt-3 flex flex-col gap-1.5 rounded-lg border border-hairline px-3 py-2.5 disabled:opacity-50"
						data-testid="source-retention"
						disabled={retentionSaving}
						aria-describedby="source-retention-hint source-retention-amend"
					>
						<legend class="text-xs font-medium text-ink">My own notes</legend>
						<span id="source-retention-hint" class="text-xs text-ink-faint">
							Whether this stays after you sign — for this note only.
						</span>
						{#if retentionError}
							<p class="text-xs text-terracotta" role="alert" data-testid="source-retention-error">
								{retentionError}
							</p>
						{/if}
						<div class="flex flex-col gap-1">
							<label class="flex items-center gap-2 text-xs text-ink-muted">
								<input
									type="radio"
									name="source-retention"
									class="h-3.5 w-3.5 accent-sage-dark"
									data-testid="source-retention-inherit"
									checked={(view.therapist_source.override ?? null) === null}
									onchange={() => chooseRetention(null)}
								/>
								Use my default
							</label>
							<label class="flex items-center gap-2 text-xs text-ink-muted">
								<input
									type="radio"
									name="source-retention"
									class="h-3.5 w-3.5 accent-sage-dark"
									data-testid="source-retention-keep"
									checked={view.therapist_source.override === true}
									onchange={() => chooseRetention(true)}
								/>
								Keep after signing
							</label>
							<label class="flex items-center gap-2 text-xs text-ink-muted">
								<input
									type="radio"
									name="source-retention"
									class="h-3.5 w-3.5 accent-sage-dark"
									data-testid="source-retention-delete"
									checked={view.therapist_source.override === false}
									onchange={() => chooseRetention(false)}
								/>
								Delete when I sign
							</label>
						</div>
						<p id="source-retention-amend" class="text-xs text-ink-faint" data-testid="source-retention-amend">{amendCostCopy}</p>
					</fieldset>
				{/if}
				{#if confirming}
					<div class="mt-3 rounded-lg border border-terracotta/40 bg-terracotta/5 p-3">
						<p class="text-ink" data-testid="source-confirm">{confirmCopy(confirming)}</p>
						<div class="mt-2 flex gap-2">
							<button
								type="button"
								class="rounded-md bg-terracotta px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
								data-testid="source-confirm-yes"
								disabled={deleting}
								onclick={confirmDelete}
							>
								{deleting ? 'Deleting…' : 'Delete'}
							</button>
							<button
								type="button"
								class="rounded-md border border-hairline px-3 py-1.5 text-xs font-medium text-ink-muted disabled:opacity-50"
								data-testid="source-confirm-no"
								disabled={deleting}
								onclick={cancelDelete}
							>
								Cancel
							</button>
						</div>
					</div>
				{/if}
				{#if deleteError}
					<p class="mt-2 text-xs text-terracotta" data-testid="source-delete-error" role="alert">
						Couldn't delete that. Nothing was removed — try again.
					</p>
				{/if}
			{/if}
		{/if}
	</div>
</div>

{#snippet sideView(key: 'therapist_source' | 'transcript', label: string, s: SourceSide, length: number)}
	<div data-testid={`source-${key}`}>
		<p class="text-xs font-medium text-ink-muted">{label}</p>
		<p class={s.present ? 'text-ink' : 'text-ink-muted'}>{stateCopy(key, s)}</p>
		{#if scopeCopy(s, length)}
			<p class="mt-0.5 text-xs text-ink-faint">{scopeCopy(s, length)}</p>
		{/if}
		{#if s.present}
			<button
				type="button"
				class="mt-1 text-xs text-ink-faint hover:text-sage"
				data-testid={`source-${key}-view`}
				onclick={() => (bodyOpen = { ...bodyOpen, [key]: !bodyOpen[key] })}
			>
				{bodyOpen[key] ? 'Hide' : 'View'}
			</button>
			{#if bodyOpen[key]}
				{#if key === 'transcript'}
					<ul
						class="mt-1 max-h-64 space-y-1 overflow-auto rounded border border-hairline bg-paper p-2 text-xs"
						data-testid={`source-${key}-body`}
					>
						{#each s.segments as seg, i (i)}
							<li class="whitespace-pre-wrap">
								{seg.text}
								{#if seg.corrected}
									<span class="ml-1 text-[10px] text-sage" data-testid="source-segment-corrected"
										>corrected by you</span
									>
								{/if}
							</li>
						{/each}
					</ul>
				{:else}
					<pre
						class="mt-1 max-h-64 overflow-auto rounded border border-hairline bg-paper p-2 text-xs whitespace-pre-wrap"
						data-testid={`source-${key}-body`}>{s.text}</pre>
				{/if}
			{/if}
			{#if status !== 'draft' || key === 'therapist_source'}
				<button
					type="button"
					class="mt-1 ml-3 text-xs text-terracotta/80 hover:text-terracotta disabled:opacity-50"
					data-testid={`source-${key}-delete`}
					aria-label={deleteLabel(key)}
					disabled={deleting}
					onclick={() => startDelete(key)}
				>
					Delete
				</button>
			{/if}
		{/if}
	</div>
{/snippet}
