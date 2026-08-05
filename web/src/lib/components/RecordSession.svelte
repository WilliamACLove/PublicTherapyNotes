<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	// M2b-1 ambient recording (spec §9). Consent-gated (server enforces; this surfaces it),
	// chunked upload every ~30s (a crash loses at most the last slice), recovery of interrupted
	// recordings via the client probe, and TranscriptReview once transcription is done. All
	// continuations key on the RECORDING id captured at start — a client switch can't reroute
	// audio or transcripts (the recording is bound to its activity server-side).
	import { createActivity, type NoteFormat } from '$lib/api/activities';
	import { ApiError } from '$lib/api/http';
	import {
		attestConsent,
		getConsent,
		revokeConsent,
		type ConsentMethod,
		type ConsentStatus
	} from '$lib/api/consent';
	import { untrack } from 'svelte';
	import {
		createRecording,
		discardRecording,
		finalizeRecording,
		getActivityRecording,
		getClientPendingRecording,
		uploadChunk,
		type Recording
	} from '$lib/api/recordings';
	import { CONSENT_TEMPLATE } from '$lib/consent';
	import { settings } from '$lib/stores/settings.svelte';
	import { ui } from '$lib/stores/ui.svelte';
	import TranscriptReview from './TranscriptReview.svelte';

	let {
		onstate,
		format
	}: { onstate: (rec: Recording | null) => void; format?: () => NoteFormat } = $props();

	const CHUNK_MS = 30_000;

	let consent = $state<ConsentStatus | null>(null);
	let consentMethod = $state<ConsentMethod>('verbal');
	let consentBusy = $state(false);
	let revokeArmed = $state(false);
	let rec = $state<Recording | null>(null);
	let phase = $state<'idle' | 'recording' | 'paused' | 'finishing' | 'error'>('idle');
	let elapsed = $state(0);
	let uploadHiccup = $state(false);
	let recError = $state<string | null>(null);
	// I2: a zero-chunk interrupted (or permanently failed) recording must never be a
	// permanent lockout — this is the two-click discard escape hatch.
	let discardArmed = $state(false);
	let recorder: MediaRecorder | null = null;
	let timerHandle: ReturnType<typeof setInterval> | null = null;
	let fetchToken = 0;
	// The upload-queue state (queue/nextSeq/drainPromise) lives INSIDE start()'s closure, one
	// set per recording session — see start(). A stalled drain from a previous recording must
	// never be able to read or mutate a later recording's queue (C3): closures over per-call
	// state make that cross-recording aliasing unrepresentable, whereas module-level state
	// shared across recordings does not.

	function setRec(r: Recording | null) {
		rec = r;
		onstate(r);
	}

	$effect(() => {
		const clientId = ui.selectedClientId;
		const token = (fetchToken += 1);
		// A client switch mid-recording: stop the recorder. Its onstop continuation carries the
		// captured recording id, so the audio still finalizes against the RIGHT activity.
		if (recorder?.state === 'recording' || recorder?.state === 'paused') recorder.stop();
		stopTimer();
		phase = 'idle';
		elapsed = 0;
		recError = null;
		uploadHiccup = false;
		discardArmed = false;
		consent = null;
		setRec(null);
		if (!clientId) return;
		getConsent(clientId)
			.then((c) => {
				if (token !== fetchToken) return;
				consent = c;
			})
			.catch(() => {
				if (token !== fetchToken) return;
				consent = { active: false };
			});
		getClientPendingRecording(clientId)
			.then((r) => {
				if (token !== fetchToken) return;
				if (r) setRec(r);
			})
			.catch(() => {
				/* probe is best-effort; recording anew still consent-gated server-side */
			});
	});

	// I1: a client-side nav away must not leave the mic capturing in the background. Its
	// onstop continuation still keys on the captured recording id, so the in-flight audio
	// still drains + finalizes correctly — this only releases the microphone + timer.
	$effect(() => {
		return () => {
			if (recorder?.state === 'recording' || recorder?.state === 'paused') recorder.stop();
			stopTimer();
		};
	});

	// m4: Sign purges the recording server-side and bumps ui.notesRevision — re-probe so a
	// stale `rec` can't keep TranscriptReview showing a purged transcript, and record-start
	// re-enables. Only notesRevision is tracked (untrack around the rest): a probe is a
	// response to a lifecycle event, not to every local state change.
	$effect(() => {
		void ui.notesRevision;
		untrack(() => {
			const current = rec;
			if (!current || live || phase === 'finishing') return;
			getActivityRecording(current.activity_id)
				.then((r) => {
					if (rec?.id === current.id) setRec(r); // null after sign; refreshed otherwise
				})
				.catch(() => {
					/* probe is best-effort; the server remains the gate */
				});
		});
	});

	async function attest() {
		const clientId = ui.selectedClientId;
		if (!clientId) return;
		consentBusy = true;
		try {
			consent = await attestConsent(clientId, consentMethod);
		} catch {
			recError = 'Could not log consent — try again.';
		} finally {
			consentBusy = false;
		}
	}

	async function revoke() {
		const clientId = ui.selectedClientId;
		if (!clientId) return;
		// I-1: "you can withdraw this consent at any time" must include RIGHT NOW — stop an
		// in-flight recording first (normal stop -> drain -> finalize -> review follows, so
		// the therapist can then discard what was captured). Stop before the network call:
		// the mic must not keep capturing even if the revoke request itself fails.
		if (recorder?.state === 'recording' || recorder?.state === 'paused') recorder.stop();
		try {
			consent = await revokeConsent(clientId);
			revokeArmed = false;
		} catch {
			recError = 'Could not revoke consent — try again.';
		}
	}

	function startTimer() {
		stopTimer();
		timerHandle = setInterval(() => {
			if (phase === 'recording') elapsed += 1;
		}, 1000);
	}

	function stopTimer() {
		if (timerHandle !== null) clearInterval(timerHandle);
		timerHandle = null;
	}

	async function start() {
		const clientId = ui.selectedClientId;
		if (!clientId || !consent?.active) return;
		recError = null;
		let stream: MediaStream | undefined;
		try {
			stream = await navigator.mediaDevices.getUserMedia({ audio: true });
			// I-3: construct the recorder FIRST so the recording row stores the mime the browser
			// will actually produce (Safari records audio/mp4, not webm) — playback and the
			// transcription upload both reuse that stored type. Not started until the handlers
			// below are wired; the existing teardown paths guard on state, so an unstarted
			// recorder here is inert if activity/recording creation fails.
			recorder = new MediaRecorder(stream);
			const recorderMime = recorder.mimeType || 'audio/webm';
			// The activity has to exist NOW (the recording binds to it) — before the reuse path can
			// PUT anything — so its format is fixed at record-start. I4 mitigation: capture the
			// clinician's CURRENT FormatPicker choice via the `format` prop (falling back to the
			// workspace default only if the caller doesn't supply one), and CaptureForm disables
			// FormatPicker for the lifetime of the recording so the frozen value stays truthful. The
			// later reuse path (CaptureForm.onGenerate) still only PUTs `inputs`, never `format`.
			const activity = await createActivity({
				client_id: clientId,
				type: 'session_note',
				format: format?.() ?? settings.defaultFormat,
				inputs: { text: '' }
			});
			const created = await createRecording(activity.id, recorderMime);
			ui.bumpNotesRevision();
			const recordingId = created.id; // every continuation below keys on THIS id
			// Upload-queue state owned by THIS recording session alone (C3): a stalled drain
			// from a previous recording closes over ITS OWN queue/nextSeq/drainPromise, so it
			// can never read or clear this recording's queue, and vice versa — cross-recording
			// aliasing is unrepresentable rather than merely avoided.
			const queue: { seq: number; blob: Blob }[] = [];
			let nextSeq = 0;
			// The active drain's promise, so every caller (ondataavailable AND onstop) awaits the
			// SAME completion instead of onstop's early-return racing finalize against an in-flight
			// upload (C1) — a late chunk 409ing against an already-finalized recording, forever.
			let drainPromise: Promise<void> | null = null;

			async function drainLoop() {
				while (queue.length > 0) {
					const item = queue[0];
					try {
						await uploadChunk(recordingId, item.seq, item.blob);
						queue.shift();
						uploadHiccup = false;
					} catch (err) {
						if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
							// Permanent — the server will never accept this chunk. Stop looping (never
							// spin forever) and say so honestly instead of the "no audio is lost" line.
							uploadHiccup = false;
							recError = 'Some audio could not be saved — the recording may be incomplete.';
							return;
						}
						uploadHiccup = true; // honest "retrying" line; retry the SAME chunk after a beat
						await new Promise((r) => setTimeout(r, 3000));
					}
				}
			}

			// A second call while one is already running returns its promise rather than resolving
			// immediately (the C1 race — onstop's `await drain()` must not resolve before the final
			// chunk actually lands).
			function drain(): Promise<void> {
				if (drainPromise) return drainPromise;
				const p = drainLoop().finally(() => {
					drainPromise = null;
				});
				drainPromise = p;
				return p;
			}

			elapsed = 0;
			recorder.ondataavailable = (e) => {
				if (!e.data.size) return;
				queue.push({ seq: nextSeq, blob: e.data });
				nextSeq += 1;
				void drain();
			};
			recorder.onstop = async () => {
				stream?.getTracks().forEach((t) => t.stop()); // release the mic, all paths
				stopTimer();
				phase = 'finishing';
				try {
					await drain(); // everything captured must land before finalize
					const done = await finalizeRecording(recordingId);
					phase = 'idle';
					// Only adopt the result if this recording is still the one on screen
					// (a client switch re-probes; the transcript stays on its own activity).
					if (rec?.id === recordingId || ui.selectedClientId === clientId) setRec(done);
				} catch {
					phase = 'error';
					recError = 'Transcription failed — you can retry from the recording notice.';
				}
			};
			recorder.start(CHUNK_MS);
			setRec(created);
			phase = 'recording';
			startTimer();
		} catch {
			stream?.getTracks().forEach((t) => t.stop());
			phase = 'error';
			recError = 'Could not start recording — check microphone access.';
		}
	}

	function stop() {
		recorder?.stop();
	}

	function togglePause() {
		if (!recorder) return;
		if (recorder.state === 'recording') {
			recorder.pause();
			phase = 'paused';
		} else if (recorder.state === 'paused') {
			recorder.resume();
			phase = 'recording';
		}
	}

	async function recover() {
		if (!rec) return;
		const recordingId = rec.id;
		recError = null;
		phase = 'finishing';
		try {
			const done = await finalizeRecording(recordingId);
			phase = 'idle';
			setRec(done);
		} catch {
			phase = 'error';
			recError = 'Could not recover the recording — the transcription service may be down.';
		}
	}

	async function discard() {
		if (!rec) return;
		const recordingId = rec.id;
		try {
			await discardRecording(recordingId);
			discardArmed = false;
			phase = 'idle';
			recError = null;
			setRec(null);
			ui.bumpSourceRevision(); // the recording this note's panel would show is gone
		} catch {
			recError = 'Could not delete the recording — try again.';
		}
	}

	function fmtElapsed(s: number): string {
		return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
	}

	const live = $derived(phase === 'recording' || phase === 'paused');
	const interrupted = $derived(rec !== null && rec.status === 'recording' && !live && phase !== 'finishing');
	const failed = $derived(rec !== null && (rec.status === 'error' || rec.status === 'transcribing') && !live && phase !== 'finishing');
</script>

<div class="flex flex-col gap-2" data-testid="record-session">
	{#if consent === null}
		<p class="text-[11px] text-ink-faint">Checking recording consent…</p>
	{:else if !consent.active}
		<div
			class="flex flex-col gap-2 rounded-lg border border-hairline bg-panel p-3"
			data-testid="consent-panel"
		>
			<p class="text-xs font-medium text-ink">Before the first recording: client consent</p>
			<p class="whitespace-pre-line text-[11px] text-ink-muted" data-testid="consent-template">
				{CONSENT_TEMPLATE}
			</p>
			<div class="flex items-center gap-2">
				<select
					bind:value={consentMethod}
					data-testid="consent-method"
					class="rounded-md border border-hairline bg-paper px-2 py-1 text-xs"
				>
					<option value="verbal">Client consented verbally</option>
					<option value="written_on_file">Written consent on file</option>
				</select>
				<button
					type="button"
					data-testid="consent-attest"
					onclick={attest}
					disabled={consentBusy}
					class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink hover:bg-paper disabled:opacity-60"
					>Log consent</button
				>
			</div>
			<p class="text-[11px] text-ink-faint">
				This logs your attestation — who, when, and which consent language — not a client
				signature.
			</p>
			<!-- The single-client bound, stated where she is standing when she decides to record.
			     `active_consent(client_id)` gates recording on the standing consent of the ONE client
			     whose file this is, and nothing in the model can express a second participant. Saying
			     so is not optional just because building it is deferred. -->
			<p class="text-[11px] text-ink-faint" data-testid="consent-single-client">Consent is recorded for this client only. If anyone else takes part in the session, the app cannot log their consent yet — you would need to document that outside the app.</p>
		</div>
	{:else}
		<!-- A RETURNING client never sees the panel above again, so the single-client bound has to
		     live here too — otherwise the therapist most likely to hit it (a returning couple, consent
		     long since on file) is the one person who never reads it. -->
		<p class="text-[11px] text-ink-faint" data-testid="consent-single-client-reminder">Covers this client only — the app cannot log anyone else's consent yet.</p>
		<p class="text-[11px] text-ink-faint" data-testid="consent-reminder">
			Consent on file — attested {consent.attested_at
				? new Date(consent.attested_at).toLocaleDateString()
				: ''}.
			{#if revokeArmed}
				<button
					type="button"
					data-testid="consent-revoke-confirm"
					onclick={revoke}
					class="text-terracotta underline">Confirm revoke</button
				>
				<button type="button" onclick={() => (revokeArmed = false)} class="underline">Keep</button>
			{:else}
				<button
					type="button"
					data-testid="consent-revoke"
					onclick={() => (revokeArmed = true)}
					class="underline hover:text-ink">Revoke</button
				>
			{/if}
		</p>
	{/if}

	<div class="flex items-center gap-2">
		{#if !live}
			<button
				type="button"
				data-testid="record-start"
				onclick={start}
				disabled={!consent?.active || phase === 'finishing' || rec !== null}
				class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted hover:bg-paper disabled:opacity-60"
			>
				Record session
			</button>
		{:else}
			<button
				type="button"
				data-testid="record-stop"
				onclick={stop}
				class="rounded-md bg-terracotta px-2 py-1 text-xs text-white"
			>
				Stop
			</button>
			<button
				type="button"
				data-testid="record-pause"
				onclick={togglePause}
				class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted hover:bg-paper"
			>
				{phase === 'paused' ? 'Resume' : 'Pause'}
			</button>
			<span class="font-mono text-xs text-ink-muted" data-testid="record-timer"
				>{fmtElapsed(elapsed)}{phase === 'paused' ? ' (paused)' : ''}</span
			>
		{/if}
		{#if phase === 'finishing'}
			<span class="text-xs text-ink-muted" data-testid="record-finishing">Transcribing…</span>
		{/if}
	</div>
	{#if live}
		<p class="text-[11px] text-ink-faint">
			Recording — saved to equipment you control as you go. Nothing goes to the cloud.
		</p>
	{/if}
	{#if uploadHiccup}
		<p class="text-[11px] text-ochre" data-testid="upload-hiccup">
			Connection hiccup — retrying so no audio is lost…
		</p>
	{/if}
	{#if recError}
		<p class="text-xs text-terracotta" data-testid="record-error">{recError}</p>
	{/if}

	{#if interrupted}
		<div
			class="flex flex-col gap-1 rounded-lg border border-ochre/50 bg-panel p-2"
			data-testid="recording-interrupted"
		>
			<p class="text-xs text-ink">
				A recording was interrupted. The audio captured so far is retained on equipment you
				control.
			</p>
			<div class="flex gap-2">
				<button
					type="button"
					data-testid="recover-recording"
					onclick={recover}
					class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs hover:bg-paper"
					>Recover what was captured</button
				>
				{#if discardArmed}
					<button
						type="button"
						data-testid="discard-interrupted-confirm"
						onclick={discard}
						class="rounded-md border border-terracotta px-2 py-1 text-xs text-terracotta hover:bg-paper"
						>Delete this recording</button
					>
					<button
						type="button"
						onclick={() => (discardArmed = false)}
						class="text-xs text-ink-faint hover:text-ink">Keep it</button
					>
				{:else}
					<button
						type="button"
						data-testid="discard-interrupted"
						onclick={() => (discardArmed = true)}
						class="text-xs text-ink-faint hover:text-terracotta">Discard</button
					>
				{/if}
			</div>
		</div>
	{/if}
	{#if failed}
		<div class="flex gap-2" data-testid="recording-retry">
			<p class="text-xs text-terracotta">Transcription didn’t finish.</p>
			<button
				type="button"
				data-testid="retry-finalize"
				onclick={recover}
				class="text-xs underline hover:text-ink">Retry</button
			>
			{#if discardArmed}
				<button
					type="button"
					data-testid="discard-interrupted-confirm"
					onclick={discard}
					class="rounded-md border border-terracotta px-2 py-1 text-xs text-terracotta hover:bg-paper"
					>Delete this recording</button
				>
				<button
					type="button"
					onclick={() => (discardArmed = false)}
					class="text-xs text-ink-faint hover:text-ink">Keep it</button
				>
			{:else}
				<button
					type="button"
					data-testid="discard-interrupted"
					onclick={() => (discardArmed = true)}
					class="text-xs text-ink-faint hover:text-terracotta">Discard</button
				>
			{/if}
		</div>
	{/if}

	{#if rec && (rec.status === 'ready_for_review' || rec.status === 'approved')}
		<TranscriptReview recording={rec} onchange={(r) => setRec(r)} />
	{/if}
</div>
