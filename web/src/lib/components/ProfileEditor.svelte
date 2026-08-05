<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { fade } from 'svelte/transition';
	import {
		getClient,
		updateClient,
		setClientRetention,
		getSourceSummary,
		deleteClientSource,
		archiveClient,
		unarchiveClient,
		type Client,
		type ClientProfilePatch,
		type ClientSourceSummary
	} from '$lib/api/client';
	import { getRetentionDefaults } from '$lib/api/retention';
	import { ApiError } from '$lib/api/http';
	import { ui } from '$lib/stores/ui.svelte';
	import { Check, ChevronDown, Loader, TriangleAlert, Sparkle } from '@lucide/svelte';

	// The 16 clinical-profile fields, minus the two dates which get their own
	// `<input type="date">` handling below (they're not part of `FormFields`).
	type DateKey = 'date_of_birth' | 'start_of_care';
	// `mindmap_framework` (Slice 5b) and the two retention overrides (session-source retention
	// slice 1) are config, not clinical-profile fields this editor edits — excluded alongside
	// the id/timestamp bookkeeping fields. The retention overrides get their own control below.
	type AllKey = Exclude<
		keyof Client,
		| 'id'
		| 'created_at'
		| 'updated_at'
		| 'mindmap_framework'
		| 'retain_therapist_source'
		| 'retain_transcript'
		| 'archived_at'
	>;
	type TextKey = Exclude<AllKey, DateKey>;
	type FormFields = Record<AllKey, string>;

	type FieldKind = 'text' | 'textarea';
	interface FieldDef {
		key: TextKey;
		label: string;
		kind: FieldKind;
		help?: string;
		accent?: boolean;
	}
	interface Group {
		title: string;
		fields: FieldDef[];
		defaultOpen?: boolean;
	}

	const groups: Group[] = [
		{
			title: 'Presenting picture',
			defaultOpen: true,
			fields: [
				{ key: 'presenting_concerns', label: 'Presenting concerns', kind: 'textarea', help: "Why they're seeking care." },
				{ key: 'presenting_symptoms', label: 'Presenting symptoms', kind: 'textarea' },
				{ key: 'insurance_diagnosis', label: 'Insurance diagnosis', kind: 'textarea', help: 'Billing code, if one applies.' }
			]
		},
		{
			title: 'Background',
			fields: [
				{ key: 'relevant_history', label: 'Relevant history', kind: 'textarea' },
				{ key: 'cultural_factors', label: 'Cultural factors', kind: 'textarea' }
			]
		},
		{
			title: 'Strengths & goals',
			fields: [
				{ key: 'strengths', label: 'Strengths', kind: 'textarea' },
				{ key: 'obstacles', label: 'Obstacles', kind: 'textarea' },
				{ key: 'long_term_goals', label: 'Long-term goals', kind: 'textarea' },
				{ key: 'short_term_goals', label: 'Short-term goals', kind: 'textarea' }
			]
		},
		{
			title: 'Risk & notes',
			fields: [
				{ key: 'risk_assessment', label: 'Risk assessment', kind: 'textarea', accent: true },
				{ key: 'additional_notes', label: 'Additional notes', kind: 'textarea' }
			]
		}
	];

	let loading = $state(false);
	let loadError = $state<string | null>(null);
	let fields = $state<FormFields | null>(null);
	let identifierError = $state<string | null>(null);
	let status = $state<'idle' | 'saving' | 'saved' | 'error'>('idle');

	// Guards against races: a fetch or save that resolves after the clinician
	// has already moved on to a different client must be dropped, not applied.
	let activeClientId: string | null = null;
	let saveTimer: ReturnType<typeof setTimeout> | undefined;
	let pendingPatch: ClientProfilePatch = {};

	type RetentionKey = 'retain_therapist_source' | 'retain_transcript';

	let workspaceDefaults = $state<Record<RetentionKey, boolean> | null>(null);
	let retention = $state<Record<RetentionKey, boolean | null> | null>(null);
	let retentionError = $state('');
	// Disables both fieldsets for the duration of any in-flight save — matching the workspace
	// settings page's pattern — so a second click can't race the first and land the radios on
	// a state that never persisted. Always reset in `finally`, so it cannot stick.
	let retentionSaving = $state(false);

	// Slice 2 — per-client roll-up, bulk delete, archive. Server-authoritative throughout:
	// counts and blast-radius numbers are always read from the last server response, never
	// assembled or decremented in the browser.
	type SourceKind = 'therapist_source' | 'transcript';
	let sourceSummary = $state<ClientSourceSummary | null>(null);
	let sourceSummaryError = $state('');
	let bulkKind = $state<SourceKind | null>(null);
	let bulkName = $state('');
	let bulkDeleting = $state(false);
	let bulkDeleteError = $state('');
	let archivedAt = $state<string | null>(null);
	let archiveConfirming = $state(false);
	let archiving = $state(false);
	let archiveError = $state('');

	const SOURCE_ROLLUP: { key: SourceKind; testid: string; label: string; lowerLabel: string }[] = [
		{ key: 'therapist_source', testid: 'therapist-source', label: 'My own notes', lowerLabel: 'my own notes' },
		{ key: 'transcript', testid: 'transcript', label: 'Session transcripts', lowerLabel: 'session transcripts' }
	];

	/** Monotonic read id — same shape as `SourcePanel`'s `fetchSeq`. `activeClientId !== id` alone
	 *  cannot separate two concurrent reads of the SAME client, and this roll-up now has a read per
	 *  `ui.sourceRevision` bump: two bulk deletes confirmed in quick succession (separate controls,
	 *  separate in-flight flags, nothing serialising them) each start one, and if the first resolves
	 *  last the roll-up renders PRE-delete counts and offers "Delete all" for material that no
	 *  longer exists — the exact false claim this branch exists to remove. */
	let summarySeq = 0;

	async function loadSourceSummary(id: string) {
		const mine = ++summarySeq;
		sourceSummaryError = '';
		try {
			const summary = await getSourceSummary(id);
			if (mine !== summarySeq || activeClientId !== id) return;
			sourceSummary = summary;
		} catch {
			if (mine !== summarySeq || activeClientId !== id) return;
			sourceSummary = null;
			sourceSummaryError = "Couldn't load what's kept for this client.";
		}
	}

	function startBulkDelete(kind: SourceKind) {
		if (bulkDeleting) return;
		bulkKind = kind;
		bulkName = '';
		bulkDeleteError = '';
	}

	function cancelBulkDelete() {
		bulkKind = null;
		bulkName = '';
		bulkDeleteError = '';
	}

	function bulkNameMatches(): boolean {
		if (!fields || !bulkKind) return false;
		const typed = bulkName.trim();
		return typed !== '' && typed === fields.identifier.trim();
	}

	function bulkLabel(kind: SourceKind): string {
		return SOURCE_ROLLUP.find((s) => s.key === kind)!.lowerLabel;
	}

	/** The amend-verification cost, stated only for `therapist_source` — mirrors
	 * `SourcePanel.confirmCopy`'s therapist_source wording exactly, adapted from "this note" to
	 * "these notes" for the bulk scope. Never appears for `transcript`: amend never joins a
	 * transcript into its verification corpus, so claiming this cost there would be false. Bulk
	 * delete is the widest act that destroys this capability — it reaches every note for the
	 * client at once — so omitting the clause here (as the per-note delete already states it)
	 * would understate exactly the surface where it matters most. */
	function bulkAmendClause(kind: SourceKind): string {
		if (kind !== 'therapist_source') return '';
		return "If you amend one of these notes later, it can't be checked against what you originally wrote — amendments still work, they're just unchecked, and the note says so.";
	}

	async function confirmBulkDelete() {
		if (!bulkKind || !bulkNameMatches() || bulkDeleting) return;
		const id = activeClientId;
		if (!id) return;
		const kind = bulkKind;
		bulkDeleting = true;
		bulkDeleteError = '';
		try {
			await deleteClientSource(id, kind);
			if (activeClientId !== id) return;
			// The bump re-reads this roll-up through the effect above — the server is the
			// authority on what survived — and the centre pane's panel with it.
			ui.bumpSourceRevision();
			if (activeClientId !== id) return;
			bulkKind = null;
			bulkName = '';
		} catch {
			if (activeClientId !== id) return;
			bulkDeleteError = "Couldn't delete that. Nothing was removed — try again.";
		} finally {
			if (activeClientId === id) bulkDeleting = false;
		}
	}

	/** Archive hides the client from the working list (destroys nothing); the confirmation
	 * dialog is only for that direction. Bringing a client back is not destructive, so it
	 * happens directly on click — no confirmation needed. */
	function onArchiveButtonClick() {
		if (archivedAt) {
			void doUnarchive();
		} else {
			archiveConfirming = true;
			archiveError = '';
		}
	}

	function cancelArchive() {
		archiveConfirming = false;
		archiveError = '';
	}

	async function confirmArchive() {
		const id = activeClientId;
		if (!id || archiving) return;
		archiving = true;
		archiveError = '';
		try {
			const updated = await archiveClient(id);
			// The archive happened server-side regardless of whether she's since switched away
			// from this client — ClientList must reflect it either way, or the dialog's own
			// "hides this client from your client list" claim goes false on the next screen.
			ui.bumpClientsRevision();
			if (activeClientId !== id) return;
			archivedAt = updated.archived_at ?? null;
			archiveConfirming = false;
		} catch {
			if (activeClientId !== id) return;
			archiveError = "Couldn't archive this client — try again.";
		} finally {
			if (activeClientId === id) archiving = false;
		}
	}

	async function doUnarchive() {
		const id = activeClientId;
		if (!id || archiving) return;
		archiving = true;
		archiveError = '';
		try {
			const updated = await unarchiveClient(id);
			ui.bumpClientsRevision();
			if (activeClientId !== id) return;
			archivedAt = updated.archived_at ?? null;
		} catch {
			if (activeClientId !== id) return;
			archiveError = "Couldn't bring this client back — try again.";
		} finally {
			if (activeClientId === id) archiving = false;
		}
	}

	onMount(async () => {
		try {
			workspaceDefaults = await getRetentionDefaults();
		} catch {
			// Leave null — the inherit option then names no outcome rather than guessing one.
			// Naming the wrong outcome is worse than naming none.
		}
	});

	const RETENTION_SOURCES: {
		key: RetentionKey;
		testid: string;
		label: string;
		hint: string;
		/** Only `retain_therapist_source` carries this: amend re-verifies against
		 * `inputs["text"]` (the therapist's own capture) — transcripts are never joined in on
		 * amend, so stating this cost on the transcript control would be a false claim. */
		amendNote?: string;
	}[] = [
		{
			key: 'retain_therapist_source',
			testid: 'therapist-source',
			label: 'My own notes',
			hint: 'What you typed or dictated about the session — your own account of it.',
			amendNote:
				'Keeping this lets a later amendment be checked against what you originally wrote — without it, amendments still work, just unchecked, and the note says so.'
		},
		{
			key: 'retain_transcript',
			testid: 'transcript',
			label: 'Session transcripts',
			hint: 'The word-for-word transcript of a recorded session, including what your client said.'
		}
	];

	async function chooseRetention(key: RetentionKey, value: boolean | null) {
		const id = activeClientId;
		if (!id || !retention || retentionSaving) return;
		const previous = retention[key];
		retentionSaving = true;
		retentionError = '';
		// Optimistic: apply the chosen value immediately, before the network round-trip settles.
		// A native <input type="radio"> flips its own DOM `checked` on click regardless of
		// Svelte's reactivity. If `retention` isn't updated until the await resolves, Svelte's
		// per-node `checked` cache (`set_checked` in
		// svelte/internal/client/dom/elements/attributes.js) never registers that native flip —
		// so reverting to the SAME value on failure is a no-op there, and the radio keeps
		// showing the choice that never saved, right next to an error saying it didn't. Writing
		// the value now keeps our state, Svelte's cache, and the DOM in lockstep at every step,
		// including the revert below.
		retention = { ...retention, [key]: value };
		try {
			const updated = await setClientRetention(id, { [key]: value });
			if (activeClientId !== id) return; // client switched mid-flight
			// Reflect what the server actually stored, not merely what was requested.
			retention = {
				retain_therapist_source: updated.retain_therapist_source ?? null,
				retain_transcript: updated.retain_transcript ?? null
			};
		} catch {
			if (activeClientId !== id) return;
			retention = { ...retention, [key]: previous }; // never show a choice that didn't save
			retentionError = 'Could not save that — the setting is unchanged.';
		} finally {
			retentionSaving = false;
		}
	}

	function defaultWord(key: RetentionKey): string {
		if (!workspaceDefaults) return '';
		return workspaceDefaults[key] ? 'keep' : "don't keep";
	}

	function toFormFields(c: Client): FormFields {
		return {
			identifier: c.identifier,
			name: c.name,
			gender: c.gender,
			date_of_birth: c.date_of_birth ?? '',
			start_of_care: c.start_of_care ?? '',
			presenting_concerns: c.presenting_concerns,
			relevant_history: c.relevant_history,
			presenting_symptoms: c.presenting_symptoms,
			insurance_diagnosis: c.insurance_diagnosis,
			strengths: c.strengths,
			obstacles: c.obstacles,
			long_term_goals: c.long_term_goals,
			short_term_goals: c.short_term_goals,
			cultural_factors: c.cultural_factors,
			risk_assessment: c.risk_assessment,
			additional_notes: c.additional_notes
		};
	}

	function resetSaveState() {
		if (saveTimer) clearTimeout(saveTimer);
		saveTimer = undefined;
		pendingPatch = {};
		status = 'idle';
		identifierError = null;
	}

	// Per FR-CM-4: switching clients fully clears this editor's working
	// state — no leftover unsaved edits or in-flight saves can bleed from
	// one client's profile into another's.
	$effect(() => {
		const id = ui.selectedClientId;
		activeClientId = id;
		resetSaveState();

		if (!id) {
			fields = null;
			loadError = null;
			retention = null;
			retentionError = '';
			sourceSummary = null;
			sourceSummaryError = '';
			bulkKind = null;
			bulkName = '';
			bulkDeleting = false;
			bulkDeleteError = '';
			archivedAt = null;
			archiveConfirming = false;
			archiving = false;
			archiveError = '';
			return;
		}

		loading = true;
		loadError = null;
		fields = null;
		retention = null;
		retentionError = '';
		sourceSummary = null;
		sourceSummaryError = '';
		bulkKind = null;
		bulkName = '';
		// `bulkDeleting`/`archiving` are reset here too, not just in their owning function's
		// `finally` — that `finally` is gated on `if (activeClientId === id)`, which correctly
		// stops a stale response from mutating the client she's since switched away from, but as
		// a side effect never fires for the client she left mid-delete/archive. Without this,
		// switching away during either action leaves every destructive control on this and every
		// later client permanently disabled, with no visible error (see Task 10 review Finding 2).
		bulkDeleting = false;
		bulkDeleteError = '';
		archivedAt = null;
		archiveConfirming = false;
		archiving = false;
		archiveError = '';
		getClient(id)
			.then((c) => {
				if (activeClientId !== id) return;
				fields = toFormFields(c);
				retention = {
					retain_therapist_source: c.retain_therapist_source ?? null,
					retain_transcript: c.retain_transcript ?? null
				};
				archivedAt = c.archived_at ?? null;
			})
			.catch((err) => {
				if (activeClientId !== id) return;
				loadError = err instanceof ApiError ? err.message : 'Could not load this client.';
			})
			.finally(() => {
				if (activeClientId !== id) return;
				loading = false;
			});
	});

	/** The roll-up re-reads on a client switch AND whenever source material changes anywhere —
	 *  a per-note delete in the centre pane, a sign purge, a discard. Deliberately its own
	 *  effect: folding `ui.sourceRevision` into the FR-CM-4 effect above would re-run all of its
	 *  reset logic (bulkKind, bulkName, archiveConfirming, the in-flight flags) on every bump,
	 *  tearing down a confirmation dialog she is in the middle of using.
	 *
	 *  Part-C 2026-07-30: without this the right pane kept offering "Delete all" for a transcript
	 *  the centre pane had just destroyed. */
	$effect(() => {
		const id = ui.selectedClientId;
		void ui.sourceRevision;
		untrack(() => {
			if (id) void loadSourceSummary(id);
		});
	});

	function isDateKey(key: AllKey): key is DateKey {
		return key === 'date_of_birth' || key === 'start_of_care';
	}

	function scheduleSave(key: AllKey, value: string) {
		if (key === 'identifier' && value.trim() === '') {
			identifierError = "Client ID can't be empty.";
			return;
		}
		identifierError = null;

		pendingPatch = {
			...pendingPatch,
			[key]: isDateKey(key) ? value || null : value
		};
		status = 'idle';
		if (saveTimer) clearTimeout(saveTimer);
		saveTimer = setTimeout(flush, 600);
	}

	function flushNow() {
		if (saveTimer) clearTimeout(saveTimer);
		saveTimer = undefined;
		flush();
	}

	async function flush() {
		saveTimer = undefined;
		if (Object.keys(pendingPatch).length === 0) return;
		const id = activeClientId;
		if (!id) return;

		const patch = pendingPatch;
		pendingPatch = {};
		status = 'saving';
		try {
			await updateClient(id, patch);
			if (activeClientId !== id) return;
			status = 'saved';
		} catch (err) {
			if (activeClientId !== id) return;
			// Put the failed edits back so the next keystroke or blur retries
			// them, with any newer edits taking precedence.
			pendingPatch = { ...patch, ...pendingPatch };
			status = 'error';
		}
	}
</script>

<div class="flex flex-col gap-4">
	{#if !ui.selectedClientId}
		<div class="flex flex-col items-start gap-2 rounded-lg border border-dashed border-hairline p-4 text-sm text-ink-muted">
			<Sparkle class="h-4 w-4 text-ink-faint" aria-hidden="true" />
			<p>Select a client to view and edit their clinical profile.</p>
		</div>
	{:else if loading}
		<p class="px-1 text-sm text-ink-muted">Loading profile…</p>
	{:else if loadError}
		<p class="rounded-lg border border-hairline bg-panel px-3 py-2 text-sm text-terracotta">{loadError}</p>
	{:else if fields}
		<div class="flex items-start justify-between gap-2">
			<div class="min-w-0">
				<h2 class="truncate font-display text-base font-medium text-ink">
					{fields.name.trim() || 'Untitled client'}
				</h2>
				<p class="truncate text-xs text-ink-faint">{fields.identifier}</p>
			</div>
			<div class="flex h-5 shrink-0 items-center gap-1 text-xs" data-testid="autosave-status">
				{#if status === 'saving'}
					<span class="flex items-center gap-1 text-ink-faint" transition:fade={{ duration: 120 }}>
						<Loader class="h-3 w-3 animate-spin" aria-hidden="true" /> Saving…
					</span>
				{:else if status === 'saved'}
					<span class="flex items-center gap-1 text-sage" transition:fade={{ duration: 120 }}>
						<Check class="h-3 w-3" aria-hidden="true" /> Saved
					</span>
				{:else if status === 'error'}
					<span class="flex items-center gap-1 text-terracotta" transition:fade={{ duration: 120 }}>
						<TriangleAlert class="h-3 w-3" aria-hidden="true" /> Couldn't save
					</span>
				{/if}
			</div>
		</div>

		<!-- Identity: always visible, no disclosure — this is what a clinician -->
		<!-- reaches for first when confirming who they're looking at. -->
		<section class="flex flex-col gap-3 rounded-lg border border-hairline bg-paper p-3">
			<span class="text-xs font-medium tracking-wide text-ink-muted uppercase">Identity</span>
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Client ID
				<input
					type="text"
					bind:value={fields.identifier}
					oninput={() => scheduleSave('identifier', fields!.identifier)}
					onblur={flushNow}
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
				/>
				{#if identifierError}
					<span class="text-terracotta">{identifierError}</span>
				{/if}
			</label>
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Name
				<input
					type="text"
					bind:value={fields.name}
					oninput={() => scheduleSave('name', fields!.name)}
					onblur={flushNow}
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
				/>
			</label>
			<div class="grid grid-cols-2 gap-2">
				<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
					Gender
					<input
						type="text"
						bind:value={fields.gender}
						oninput={() => scheduleSave('gender', fields!.gender)}
						onblur={flushNow}
						class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
					/>
				</label>
				<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
					Date of birth
					<input
						type="date"
						bind:value={fields.date_of_birth}
						onchange={() => scheduleSave('date_of_birth', fields!.date_of_birth)}
						onblur={flushNow}
						class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
					/>
				</label>
			</div>
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Start of care
				<input
					type="date"
					bind:value={fields.start_of_care}
					onchange={() => scheduleSave('start_of_care', fields!.start_of_care)}
					onblur={flushNow}
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
				/>
			</label>
		</section>

		<!-- Clinical detail lives behind disclosures so the panel reads as a -->
		<!-- calm summary, not an intake wall — expand only what's relevant. -->
		{#each groups as group (group.title)}
			<details class="group rounded-lg border border-hairline bg-paper" open={group.defaultOpen}>
				<summary
					class="flex cursor-pointer list-none items-center justify-between px-3 py-2 text-xs font-medium tracking-wide text-ink-muted uppercase select-none"
				>
					{group.title}
					<ChevronDown class="h-3.5 w-3.5 text-ink-faint transition-transform group-open:rotate-180" aria-hidden="true" />
				</summary>
				<div class="flex flex-col gap-3 px-3 pb-3">
					{#each group.fields as f (f.key)}
						<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
							{f.label}
							<textarea
								rows={f.key === 'insurance_diagnosis' ? 2 : 3}
								bind:value={fields[f.key]}
								oninput={() => scheduleSave(f.key, fields![f.key])}
								onblur={flushNow}
								class="resize-none rounded border bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage {f.accent
									? 'border-terracotta/30'
									: 'border-hairline'}"
							></textarea>
							{#if f.help}
								<span class="font-normal text-ink-faint">{f.help}</span>
							{/if}
						</label>
					{/each}
				</div>
			</details>
		{/each}

		{#if retention}
			<section class="flex flex-col gap-3 rounded-xl border border-hairline bg-panel p-4">
				<div class="flex flex-col gap-0.5">
					<h3 class="text-sm font-medium text-ink">Session material for this client</h3>
					<p class="text-xs text-ink-muted" data-testid="client-retention-description">
						Overrides your default for this client only. Anything kept stays on equipment you
						control — keeping it doesn't send it anywhere new. This applies to notes you sign
						from now on. Changing it now doesn't delete anything on its own.
					</p>
				</div>

				{#if retentionError}
					<p class="text-xs text-terracotta" role="alert" data-testid="client-retention-error">
						{retentionError}
					</p>
				{/if}

				{#each RETENTION_SOURCES as source (source.key)}
					<fieldset
						class="flex flex-col gap-1.5 rounded-lg border border-hairline px-3 py-2.5 disabled:opacity-50"
						data-testid="client-retention-{source.testid}"
						disabled={retentionSaving}
						aria-describedby={source.amendNote
							? `retention-${source.testid}-hint retention-${source.testid}-amend`
							: `retention-${source.testid}-hint`}
					>
						<legend class="text-xs font-medium text-ink">{source.label}</legend>
						<span id="retention-{source.testid}-hint" class="text-xs text-ink-faint">{source.hint}</span>
						<div class="flex flex-col gap-1">
							<label class="flex items-center gap-2 text-xs text-ink-muted">
								<input
									type="radio"
									name="retention-{source.testid}"
									class="h-3.5 w-3.5 accent-sage-dark"
									data-testid="retention-{source.testid}-inherit"
									checked={retention[source.key] === null}
									onchange={() => chooseRetention(source.key, null)}
								/>
								Use my default{defaultWord(source.key) ? ` (${defaultWord(source.key)})` : ''}
							</label>
							<label class="flex items-center gap-2 text-xs text-ink-muted">
								<input
									type="radio"
									name="retention-{source.testid}"
									class="h-3.5 w-3.5 accent-sage-dark"
									data-testid="retention-{source.testid}-keep"
									checked={retention[source.key] === true}
									onchange={() => chooseRetention(source.key, true)}
								/>
								Keep after signing
							</label>
							<label class="flex items-center gap-2 text-xs text-ink-muted">
								<input
									type="radio"
									name="retention-{source.testid}"
									class="h-3.5 w-3.5 accent-sage-dark"
									data-testid="retention-{source.testid}-discard"
									checked={retention[source.key] === false}
									onchange={() => chooseRetention(source.key, false)}
								/>
								Delete when I sign
							</label>
						</div>
						{#if source.amendNote}
							<p id="retention-{source.testid}-amend" class="text-xs text-ink-faint">
								{source.amendNote}
							</p>
						{/if}
					</fieldset>
				{/each}
			</section>
		{/if}

		{#if sourceSummary}
			<section class="flex flex-col gap-3 rounded-xl border border-hairline bg-panel p-4" data-testid="client-source-rollup">
				<h3 class="text-sm font-medium text-ink">What's kept right now, on signed notes</h3>
				<!-- The header alone read as a completeness claim, but drafts are excluded by design
				     (their material is still feeding generation, verification and the safety scan),
				     so a draft holding her capture is invisible here. Saying so is the difference
				     between a scoped count and a false total (round-3 review, Minor 5). Counts are
				     per NOTE, not per version: `client_source_summary` folds an amended note's rows
				     onto one note (Minor 4). -->
				<p class="-mt-2 text-xs text-ink-faint" data-testid="client-source-rollup-scope">
					A draft you're still working on isn't counted here — nothing has been decided about its
					material yet.
				</p>

				{#if bulkDeleteError}
					<p class="text-xs text-terracotta" role="alert" data-testid="bulk-delete-error">
						{bulkDeleteError}
					</p>
				{/if}

				<div class="flex flex-col gap-2">
					{#each SOURCE_ROLLUP as s (s.key)}
						{@const count = sourceSummary[s.key]}
						<div class="flex items-center justify-between gap-2 text-xs text-ink-muted">
							<span>{s.label} — kept on {count.kept} of {count.total} notes</span>
							<button
								type="button"
								class="shrink-0 rounded-md border border-hairline px-2 py-1 text-xs font-medium text-terracotta/80 transition-colors hover:text-terracotta disabled:opacity-40 disabled:hover:text-terracotta/80"
								data-testid="bulk-delete-{s.testid}"
								disabled={count.kept === 0 || bulkDeleting}
								onclick={() => startBulkDelete(s.key)}
							>
								Delete all
							</button>
						</div>
					{/each}
				</div>

				{#if bulkKind}
					<div class="rounded-lg border border-terracotta/40 bg-terracotta/5 p-3" data-testid="bulk-delete-confirm">
						<p class="font-medium text-ink">
							Delete {bulkLabel(bulkKind)} for all {sourceSummary[bulkKind].kept} notes for {fields.identifier}?
						</p>
						<p class="mt-1 text-xs text-ink-muted">
							This can't be undone, and it reaches notes you signed under a different setting.
							The notes themselves are kept — only the material they were written from is
							deleted.
						</p>
						{#if bulkAmendClause(bulkKind)}
							<p class="mt-1 text-xs text-ink-muted">{bulkAmendClause(bulkKind)}</p>
						{/if}
						<p class="mt-1 text-xs text-ink-muted">Type the client's ID to confirm.</p>
						<label class="mt-2 flex flex-col gap-1 text-xs font-medium text-ink-muted">
							Client ID
							<input
								type="text"
								class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
								data-testid="bulk-delete-name"
								bind:value={bulkName}
								disabled={bulkDeleting}
							/>
						</label>
						<div class="mt-2 flex gap-2">
							<button
								type="button"
								class="rounded-md bg-terracotta px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
								data-testid="bulk-delete-yes"
								disabled={!bulkNameMatches() || bulkDeleting}
								onclick={confirmBulkDelete}
							>
								{bulkDeleting ? 'Deleting…' : 'Delete all'}
							</button>
							<button
								type="button"
								class="rounded-md border border-hairline px-3 py-1.5 text-xs font-medium text-ink-muted disabled:opacity-50"
								data-testid="bulk-delete-no"
								disabled={bulkDeleting}
								onclick={cancelBulkDelete}
							>
								Cancel
							</button>
						</div>
					</div>
				{/if}
			</section>
		{:else if sourceSummaryError}
			<p class="rounded-lg border border-hairline bg-panel px-3 py-2 text-xs text-terracotta" data-testid="client-source-rollup-error">
				{sourceSummaryError}
			</p>
		{/if}

		<section class="flex flex-col gap-2 rounded-xl border border-hairline bg-panel p-4">
			<h3 class="text-sm font-medium text-ink">Client status</h3>

			{#if archiveError}
				<p class="text-xs text-terracotta" role="alert" data-testid="archive-error">
					{archiveError}
				</p>
			{/if}

			<button
				type="button"
				class="self-start rounded-md border border-hairline px-3 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:bg-sage-soft disabled:opacity-50"
				data-testid="archive-client"
				disabled={archiving}
				onclick={onArchiveButtonClick}
			>
				{archivedAt ? 'Bring this client back' : 'Archive this client'}
			</button>

			{#if archiveConfirming}
				<div class="rounded-lg border border-hairline bg-paper p-3" data-testid="archive-confirm">
					<p class="font-medium text-ink">Archive {fields.identifier}?</p>
					<p class="mt-1 text-xs text-ink-muted">
						Archiving hides this client from your client list. All signed notes{#if sourceSummary}{' '}({sourceSummary.therapist_source.total} on file){/if} are kept and stay retrievable, and you can bring the client back at any time. Nothing is deleted — session material you've chosen to keep stays kept.
					</p>
					<div class="mt-2 flex gap-2">
						<button
							type="button"
							class="rounded-md bg-sage px-3 py-1.5 text-xs font-medium text-panel disabled:opacity-50"
							data-testid="archive-confirm-yes"
							disabled={archiving}
							onclick={confirmArchive}
						>
							{archiving ? 'Archiving…' : 'Archive'}
						</button>
						<button
							type="button"
							class="rounded-md border border-hairline px-3 py-1.5 text-xs font-medium text-ink-muted disabled:opacity-50"
							data-testid="archive-confirm-no"
							disabled={archiving}
							onclick={cancelArchive}
						>
							Cancel
						</button>
					</div>
				</div>
			{/if}
		</section>
	{/if}
</div>
