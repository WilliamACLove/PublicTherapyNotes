<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Center-pane capture: a free-form account of the session plus the few
	 * structured bits (date, location) generation needs, one primary
	 * Generate action, and — once generation starts — the note filling in
	 * live below. This component owns capture -> create -> stream and hands
	 * `NoteView` the activity id plus the live-accumulating text; `NoteView`
	 * takes it from there (edit, autosave, Sign, Amend) for the rest of that
	 * activity's lifecycle.
	 *
	 * Per FR-CM-4 (activity isolation): switching clients must drop any
	 * in-progress capture or note, exactly like `ProfileEditor` does for the
	 * profile pane. The `$effect` below keyed on `ui.selectedClientId`
	 * enforces that, and bumps `genToken` so a stream still in flight from
	 * the previous client stops updating state after the switch. Setting
	 * `activityId = null` there (and again at the top of every new
	 * generation) also tears down any mounted `NoteView` so its internal
	 * edit/sign state never bleeds into a different activity.
	 *
	 * `format` seeds from `settings.defaultFormat` (Task 11's Settings page)
	 * both at mount and again on every client-switch reset — a workspace-level
	 * default, not a per-client one, so it deliberately does *not* come from
	 * `ui`. `FormatPicker` below still lets the clinician override it per note
	 * — except once a recording exists: `RecordSession.start()` reads `format`
	 * (via the `format` prop, a getter so it captures the CURRENT value at
	 * record-start rather than whatever it was at mount) to fix the activity's
	 * format server-side, and the picker is then disabled so its frozen,
	 * displayed value stays truthful for the rest of that recording's life
	 * (I4 mitigation — the reuse PUT can't carry a format change).
	 */
	import { Sparkle, Loader } from '@lucide/svelte';
	import { createActivity, generate, updateActivityInputs, type NoteFormat } from '$lib/api/activities';
	import { ApiError } from '$lib/api/http';
	import { isCloudModelId } from '$lib/api/models';
	import { transcribeAudio } from '$lib/api/transcription';
	import type { Recording } from '$lib/api/recordings';
	import { ui } from '$lib/stores/ui.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import FormatPicker from './FormatPicker.svelte';
	import ModelPicker from './ModelPicker.svelte';
	import NoteView from './NoteView.svelte';
	import RecordSession from './RecordSession.svelte';

	const LOCATIONS = ['In-Person', 'First Telehealth', 'Subsequent Telehealth'] as const;
	type Location = (typeof LOCATIONS)[number];

	function todayIso(): string {
		return new Date().toISOString().slice(0, 10);
	}

	let text = $state('');
	let sessionDate = $state(todayIso());
	let location = $state<Location>(LOCATIONS[0]);
	let format = $state<NoteFormat>(settings.defaultFormat);
	let model = $state<string>(settings.defaultModel);

	let activityId = $state<string | null>(null);
	let noteText = $state('');
	let generating = $state(false);
	let genError = $state<string | null>(null);
	// Set when a cloud model was attempted on a recorded-session note and the server refused
	// (409). Rendered as a CALM notice, not the terracotta error — the pin (below) normally
	// makes this unreachable, so this is honest defense-in-depth. Cleared on each generate and
	// on client switch.
	let recordingCloudBlocked = $state(false);

	// Bumped on every client switch (and captured per-generation) so a
	// stream that's still resolving from a client the clinician has since
	// left can recognize it's stale and stop touching state.
	let genToken = 0;

	// Same idiom as `genToken`, for dictation: captured when recording starts,
	// bumped on every client switch. Lets `onstop`'s async continuation (which
	// spans the switch-to-a-new-client window) detect it's stale and discard
	// the transcript instead of appending client A's words into client B's
	// capture field (FR-CM-4 — this was a real cross-client leak).
	let dictateToken = 0;

	// Dictation: records the mic locally, sends the clip to the local
	// transcription service (never the gateway/cloud), and appends the
	// transcript to `text`. Honest states only — recording / transcribing /
	// error (mic-denied or transcribe failure) — never a silent no-op.
	let dictateState = $state<'idle' | 'recording' | 'transcribing' | 'error'>('idle');
	// Set when the most recent dictation resolved to an empty transcript (a genuinely
	// silent clip) — not an error, but per "never a silent no-op" the clinician still
	// gets an honest note that nothing was added. Cleared on the next dictate attempt
	// and on client switch.
	let noSpeechDetected = $state(false);
	let recorder: MediaRecorder | null = null;
	let chunks: Blob[] = [];

	// M2b-1: the ambient recording's state, reported up by RecordSession. When a recording
	// exists, generation reuses ITS activity, cloud models are pinned off, and generate waits
	// for an approve-or-discard decision (never silently exclude a pending transcript).
	let rec = $state<Recording | null>(null);

	$effect(() => {
		// Reading this establishes the dependency; the reset itself doesn't
		// need the value.
		void ui.selectedClientId;

		genToken += 1;
		dictateToken += 1;
		text = '';
		sessionDate = todayIso();
		location = LOCATIONS[0];
		format = settings.defaultFormat;
		model = settings.defaultModel;
		activityId = null;
		noteText = '';
		generating = false;
		genError = null;
		recordingCloudBlocked = false;
		if (recorder?.state === 'recording') recorder.stop();
		dictateState = 'idle';
		noSpeechDetected = false;
		rec = null;
	});

	// 2026-08-02: a source DELETION invalidates the preserved capture — this component stays
	// mounted-hidden to keep her typed text across navigation, so without this the text she just
	// deleted is still in browser state and the next Generate PUTs it back onto a row whose
	// receipt says she deleted it.
	//
	// Deliberately NARROW, and separate from the client-switch reset above. `sourceRevision` is
	// bumped by six unrelated actions (sign, draft delete, recording discard, transcript discard,
	// bulk delete, profile edit); routing them all into the full reset unmounted the note the
	// delete confirm had just promised would stay, dropped a signed note off screen, and wiped
	// typed capture that exists nowhere but this browser. Only the capture text is cleared, and
	// only when the bump names the very activity this form is holding.
	$effect(() => {
		void ui.sourceRevision;
		if (ui.sourceRevisionActivityId && ui.sourceRevisionActivityId === activityId) {
			text = '';
		}
	});

	async function toggleDictation() {
		if (dictateState === 'recording') {
			recorder?.stop();
			return;
		}
		if (dictateState === 'transcribing') return;
		// Capture the client this recording belongs to *now*, at record-start — mirrors
		// `onGenerate`'s `genToken` capture. `onstop` (and the transcribe it awaits) can
		// resolve long after the clinician has switched clients; comparing against the
		// live `dictateToken` at each step lets it recognize that and discard cleanly.
		const token = (dictateToken += 1);
		noSpeechDetected = false;
		let stream: MediaStream | undefined;
		try {
			stream = await navigator.mediaDevices.getUserMedia({ audio: true });
			chunks = [];
			recorder = new MediaRecorder(stream);
			recorder.ondataavailable = (e) => {
				if (e.data.size) chunks.push(e.data);
			};
			recorder.onstop = async () => {
				stream?.getTracks().forEach((t) => t.stop()); // release the mic
				if (token !== dictateToken) return; // client changed mid-recording — discard, leave the new client's text untouched
				dictateState = 'transcribing';
				try {
					const { text: transcript } = await transcribeAudio(new Blob(chunks, { type: 'audio/webm' }));
					if (token !== dictateToken) return; // client changed while transcribing — discard the transcript, don't touch state
					if (transcript) {
						appendCaptured(transcript);
					} else {
						// Genuinely silent clip — not an error, but never a silent no-op either.
						noSpeechDetected = true;
					}
					dictateState = 'idle';
				} catch {
					if (token !== dictateToken) return;
					dictateState = 'error';
				}
			};
			recorder.start();
			dictateState = 'recording';
		} catch {
			// If getUserMedia succeeded but constructing/starting the recorder threw, the
			// stream is still open — release it here since `onstop` (the only other place
			// that stops tracks) is never reached on this path.
			stream?.getTracks().forEach((t) => t.stop());
			dictateState = 'error'; // mic permission denied / unavailable / recorder failed to start
		}
	}

	// Appends transcribed text to the existing capture `text` state (space-join if non-empty).
	function appendCaptured(t: string) {
		text = text ? `${text.trim()} ${t.trim()}` : t.trim();
	}

	let recPending = $derived(rec !== null && rec.status !== 'approved');
	let canGenerate = $derived(
		(text.trim().length > 0 || rec?.status === 'approved') && !generating && !recPending
	);

	// A recorded-session note stays on equipment you control (NFR-SEC-1). Pin it to a real LOCAL
	// model — NOT settings.defaultModel, which can itself be a cloud model (the Part-C bug: a
	// cloud workspace default left a recorded note holding a cloud model → a doomed 409).
	$effect(() => {
		if (rec !== null && isCloudModelId(model)) model = settings.firstLocalModel();
	});

	async function onGenerate() {
		const clientId = ui.selectedClientId;
		const body = text.trim();
		// Empty typed text is only a no-op guard when there's no approved recording to fall
		// back on — with one, the transcript is the sole source and empty capture is correct
		// (C2: an enabled Generate button must never silently no-op).
		if (!clientId || (!body && rec?.status !== 'approved') || generating) return;

		const token = (genToken += 1);
		generating = true;
		genError = null;
		recordingCloudBlocked = false;
		noteText = '';
		activityId = null;

		try {
			let activity: { id: string };
			if (rec?.status === 'approved') {
				// The activity already exists (created at record-start, the recording is bound to
				// it). Persist the typed capture onto it, then generate against the SAME activity.
				activity = { id: rec.activity_id };
				await updateActivityInputs(rec.activity_id, {
					text: body,
					session_date: sessionDate,
					location
				});
			} else {
				activity = await createActivity({
					client_id: clientId,
					type: 'session_note',
					format,
					inputs: { text: body, session_date: sessionDate, location }
				});
			}
			if (token !== genToken) return;
			activityId = activity.id;
			ui.bumpNotesRevision();

			let sawError = false;
			for await (const evt of generate(activity.id, model)) {
				if (token !== genToken) return;
				if (evt.type === 'error') {
					sawError = true;
					genError = evt.message ?? "The local model couldn't be reached — please try again.";
					noteText = '';
					activityId = null;
					break;
				}
				noteText += evt.text;
			}
			if (token !== genToken || sawError) return;
		} catch (err) {
			if (token !== genToken) return;
			// Mirrors the `sawError` branch above, for an error THROWN mid-`for await` (the fetch
			// body aborting, the API process dying after headers) rather than delivered as an
			// error event. Without this, `{#if activityId}` below mounts NoteView over text a
			// model partly produced — and may have sent to a cloud provider — while the API's
			// failure path returns before writing provenance (`app/activities.py`), so the trust
			// receipt reads "No model ran on this version." A false claim understating egress is
			// the worst direction; drop the partial note instead.
			noteText = '';
			activityId = null;
			// A 409 here can come from the PUT (updateActivityInputs) OR from generate() — and
			// either can 409 for a reason that has NOTHING to do with the cloud pin (e.g. the
			// note was signed out-of-band: "signed notes are immutable" / "cannot regenerate a
			// signed note"). Route to the calm notice only when the server's own detail confirms
			// it's genuinely the cloud-pin refusal (services/api/app/activities.py:198); anything
			// else falls through to the honest `genError` path below. If the server's cloud-pin
			// copy ever changes, this degrades safely — the notice just shows the real
			// `err.detail` instead, never a false claim.
			if (
				err instanceof ApiError &&
				err.status === 409 &&
				rec !== null &&
				(err.detail ?? '').includes('cloud models are unavailable')
			) {
				// Cloud refused on a recorded-session note — calm, not a red error.
				recordingCloudBlocked = true;
			} else if (err instanceof ApiError) {
				genError = err.detail ?? err.message;
			} else {
				genError = 'Could not generate this note.';
			}
		} finally {
			if (token === genToken) generating = false;
		}
	}
</script>

{#if !ui.selectedClientId}
	<!-- This is the whole-pane "nothing selected yet" hero, not a list empty-state —
	     it's centered and uses the sage accent icon because it's the entry point to
	     the workspace, not a "no items" notice. ClientList/HistoryList/Icd10Lookup use
	     a shared dashed-card idiom (border-dashed + muted icon) for their in-pane empty
	     states instead; the two read as one family via shared ink/sage tokens without
	     forcing this hero into that compact card treatment. -->
	<div class="flex max-w-sm flex-col items-center gap-3 text-center">
		<Sparkle class="h-6 w-6 text-sage" aria-hidden="true" />
		<h1 class="font-display text-xl font-medium">Choose a client to begin</h1>
		<p class="text-sm text-ink-muted">
			Once a client is selected, capture a session and its note will take shape here.
		</p>
	</div>
{:else}
	<div class="flex w-full max-w-[38rem] flex-col gap-6" data-testid="capture-form">
		<div>
			<h1 class="font-display text-xl font-medium">New session note</h1>
			<p class="text-sm text-ink-muted">
				Write freely about the session — a full note will be generated from this.
			</p>
		</div>

		<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
			Session account
			<textarea
				rows="8"
				bind:value={text}
				disabled={generating}
				placeholder="What happened in the session?"
				class="resize-none rounded-lg border border-hairline bg-panel px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-sage disabled:opacity-60"
				data-testid="capture-text"
			></textarea>
		</label>

		<div class="flex flex-col gap-1">
			<div class="flex items-center gap-2">
				<button
					type="button"
					data-testid="dictate-toggle"
					onclick={toggleDictation}
					disabled={dictateState === 'transcribing'}
					class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted hover:bg-paper disabled:opacity-60"
				>
					{dictateState === 'recording'
						? 'Stop'
						: dictateState === 'transcribing'
							? 'Transcribing…'
							: 'Dictate'}
				</button>
				{#if dictateState === 'error'}
					<p class="text-xs text-terracotta" data-testid="dictate-error">
						Couldn’t transcribe — check microphone access and that the app is running, then try
						again.
					</p>
				{/if}
			</div>
			<p class="text-[11px] text-ink-faint">
				Transcribed on equipment you control and discarded — the audio never goes to the cloud.
			</p>
			{#if dictateState === 'idle' && noSpeechDetected}
				<p class="text-[11px] text-ink-faint" data-testid="dictate-no-speech">
					No speech detected — nothing was added.
				</p>
			{/if}
		</div>

		<RecordSession onstate={(r) => (rec = r)} format={() => format} />
		{#if recPending}
			<p class="text-[11px] text-ink-faint" data-testid="record-pending-hint">
				Finish the recording — approve or discard its transcript — before generating, so the note
				honestly reflects what you decided to include.
			</p>
		{/if}

		<div class="grid grid-cols-2 gap-3">
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Session date
				<input
					type="date"
					bind:value={sessionDate}
					disabled={generating}
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage disabled:opacity-60"
					data-testid="capture-date"
				/>
			</label>
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Location
				<select
					bind:value={location}
					disabled={generating}
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage disabled:opacity-60"
					data-testid="capture-location"
				>
					{#each LOCATIONS as loc (loc)}
						<option value={loc}>{loc}</option>
					{/each}
				</select>
			</label>
		</div>

		<div class="flex items-center justify-between gap-3">
			<div class="flex items-center gap-3">
				{#if !ui.simpleMode}
					<ModelPicker bind:value={model} disabled={generating} cloudDisabled={rec !== null} />
				{/if}
				<FormatPicker bind:value={format} disabled={generating || rec !== null} />
			</div>

			<button
				type="button"
				disabled={!canGenerate}
				onclick={onGenerate}
				class="flex items-center gap-1.5 rounded-md bg-sage px-4 py-2 text-sm font-medium text-panel transition-colors hover:bg-sage-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage disabled:opacity-60"
				data-testid="generate-button"
			>
				{#if generating}
					<Loader class="h-4 w-4 animate-spin" aria-hidden="true" />
					Generating…
				{:else}
					<Sparkle class="h-4 w-4" aria-hidden="true" />
					Generate note
				{/if}
			</button>
		</div>

		{#if rec !== null && !recordingCloudBlocked}
			<p class="text-[11px] text-ink-faint" data-testid="recording-local-only-notice">
				Notes from a session recording are written on your own equipment, so the recording
				stays under your control — cloud models aren't available for these notes.
			</p>
		{/if}

		{#if genError}
			<!-- Two intentional error tiers across the app: this is an inline field/action
			     error (compact text-xs, no border) attached to the Generate action right
			     above it; block-level load errors (a whole list/pane failing to load) use
			     the heavier bordered box — see ClientList/HistoryList loadError. Keep this
			     one compact so it doesn't outweigh the form it's reporting on. -->
			<p class="text-xs text-terracotta" data-testid="generate-error">{genError}</p>
		{/if}

		{#if recordingCloudBlocked}
			<p class="text-xs text-ink-muted" data-testid="recording-cloud-notice">
				Notes from a session recording are written on your own equipment, so the recording
				stays under your control. Cloud models aren't available for these notes.
			</p>
		{/if}

		{#if activityId}
			<!-- cloudDisabled: a live recording on this note pins it local (NFR-SEC-1) — the
			     mindmap picker must say so too, not just the generate picker above. -->
			<NoteView {activityId} note={noteText} {generating} cloudDisabled={rec !== null} />
		{/if}
	</div>
{/if}
