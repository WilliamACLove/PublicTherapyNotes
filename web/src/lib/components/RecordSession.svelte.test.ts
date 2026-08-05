// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import RecordSession from './RecordSession.svelte';
import { ui } from '$lib/stores/ui.svelte';
import * as consentApi from '$lib/api/consent';
import * as recApi from '$lib/api/recordings';
import * as actApi from '$lib/api/activities';
import type { Recording } from '$lib/api/recordings';

vi.mock('$lib/api/consent', () => ({
	getConsent: vi.fn(),
	attestConsent: vi.fn(),
	revokeConsent: vi.fn()
}));
vi.mock('$lib/api/recordings', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/recordings')>();
	return {
		...actual,
		createRecording: vi.fn(),
		uploadChunk: vi.fn(),
		finalizeRecording: vi.fn(),
		getClientPendingRecording: vi.fn(),
		getActivityRecording: vi.fn(),
		getSegments: vi.fn(),
		discardRecording: vi.fn()
	};
});
vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return { ...actual, createActivity: vi.fn() };
});

class FakeMediaRecorder {
	static instances: FakeMediaRecorder[] = [];
	static nextMimeType = ''; // '' mirrors a browser that reports no mimeType until data flows
	state = 'inactive';
	mimeType = FakeMediaRecorder.nextMimeType;
	ondataavailable: ((e: { data: Blob }) => void) | null = null;
	onstop: (() => void) | null = null;
	stream: { getTracks: () => { stop: () => void }[] };
	constructor(stream: never, _opts?: never) {
		this.stream = stream as never;
		FakeMediaRecorder.instances.push(this);
	}
	start(_timeslice?: number) {
		this.state = 'recording';
	}
	pause() {
		this.state = 'paused';
	}
	resume() {
		this.state = 'recording';
	}
	stop() {
		this.state = 'inactive';
		this.ondataavailable?.({ data: new Blob(['final'], { type: 'audio/webm' }) });
		this.onstop?.();
	}
	emitChunk() {
		this.ondataavailable?.({ data: new Blob(['chunk'], { type: 'audio/webm' }) });
	}
}

function rec(over: Partial<Recording> = {}): Recording {
	return {
		id: 'r1',
		activity_id: 'a1',
		status: 'recording',
		mime_type: 'audio/webm',
		started_at: '2026-07-22T10:00:00Z',
		finalized_at: null,
		error_detail: null,
		segment_count: 0,
		...over
	};
}

beforeEach(() => {
	FakeMediaRecorder.instances = [];
	FakeMediaRecorder.nextMimeType = '';
	vi.stubGlobal('MediaRecorder', FakeMediaRecorder as never);
	Object.assign(navigator, {
		mediaDevices: {
			getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: vi.fn() }] })
		}
	});
	ui.selectClient('c1');
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: false });
	vi.mocked(recApi.getClientPendingRecording).mockResolvedValue(null);
});

test('no consent: record disabled, template shown, attest logs consent and unlocks', async () => {
	vi.mocked(consentApi.attestConsent).mockResolvedValue({
		active: true,
		method: 'verbal',
		template_version: '2026-07-22.1',
		attested_at: '2026-07-22T10:00:00Z'
	});
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => getByTestId('consent-panel'));
	expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(true);
	// the template the therapist reads to the client is right there
	expect(getByTestId('consent-template').textContent).toContain('never sent to anyone else');
	await fireEvent.click(getByTestId('consent-attest'));
	await waitFor(() => expect(consentApi.attestConsent).toHaveBeenCalledWith('c1', 'verbal'));
	await waitFor(() =>
		expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false)
	);
	expect(getByTestId('consent-reminder').textContent).toContain('Consent on file');
});

test('start: creates activity + recording bound to it, starts a timesliced MediaRecorder', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	const onstate = vi.fn();
	const { getByTestId } = render(RecordSession, { onstate });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(recApi.createRecording).toHaveBeenCalledWith('a1', 'audio/webm'));
	expect(actApi.createActivity).toHaveBeenCalled();
	expect(onstate).toHaveBeenCalledWith(rec());
	expect(FakeMediaRecorder.instances).toHaveLength(1);
	expect(FakeMediaRecorder.instances[0].state).toBe('recording');
	await waitFor(() => getByTestId('record-timer'));
});

test('chunks upload with increasing seq; stop finalizes and reports ready_for_review', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	vi.mocked(recApi.uploadChunk).mockResolvedValue(undefined);
	const ready = rec({ status: 'ready_for_review', segment_count: 2 });
	vi.mocked(recApi.finalizeRecording).mockResolvedValue(ready);
	vi.mocked(recApi.getSegments).mockResolvedValue([]);
	const onstate = vi.fn();
	const { getByTestId } = render(RecordSession, { onstate });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(1));
	FakeMediaRecorder.instances[0].emitChunk();
	await waitFor(() => expect(recApi.uploadChunk).toHaveBeenCalledWith('r1', 0, expect.any(Blob)));
	await fireEvent.click(getByTestId('record-stop'));
	// final chunk (seq 1) then finalize
	await waitFor(() => expect(recApi.uploadChunk).toHaveBeenCalledWith('r1', 1, expect.any(Blob)));
	await waitFor(() => expect(recApi.finalizeRecording).toHaveBeenCalledWith('r1'));
	await waitFor(() => expect(onstate).toHaveBeenCalledWith(ready));
});

test('stop waits for the in-flight final chunk before finalizing', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	let resolveUpload!: () => void;
	vi.mocked(recApi.uploadChunk).mockReturnValue(
		new Promise((r) => {
			resolveUpload = () => r(undefined);
		})
	);
	vi.mocked(recApi.finalizeRecording).mockReset();
	vi.mocked(recApi.finalizeRecording).mockResolvedValue(rec({ status: 'ready_for_review' }));
	vi.mocked(recApi.getSegments).mockResolvedValue([]);
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(1));
	FakeMediaRecorder.instances[0].emitChunk(); // seq 0, upload left unresolved (in flight)
	await fireEvent.click(getByTestId('record-stop')); // seq 1 (the final chunk) queued behind seq 0
	await new Promise((r) => setTimeout(r, 20));
	expect(recApi.finalizeRecording).not.toHaveBeenCalled();
	resolveUpload();
	await waitFor(() => expect(recApi.finalizeRecording).toHaveBeenCalledWith('r1'));
});

test('recovery: an interrupted recording surfaces recover/discard, never silently vanishes', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(recApi.getClientPendingRecording).mockResolvedValue(rec()); // status 'recording' = interrupted
	const ready = rec({ status: 'ready_for_review' });
	vi.mocked(recApi.finalizeRecording).mockResolvedValue(ready);
	vi.mocked(recApi.getSegments).mockResolvedValue([]);
	const onstate = vi.fn();
	const { getByTestId } = render(RecordSession, { onstate });
	await waitFor(() => getByTestId('recording-interrupted'));
	expect(getByTestId('recording-interrupted').textContent).toContain('interrupted');
	await fireEvent.click(getByTestId('recover-recording'));
	await waitFor(() => expect(recApi.finalizeRecording).toHaveBeenCalledWith('r1'));
	await waitFor(() => expect(onstate).toHaveBeenCalledWith(ready));
});

test('start captures the current FormatPicker choice, not always the workspace default', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	const { getByTestId } = render(RecordSession, { onstate: vi.fn(), format: () => 'SOAP' });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() =>
		expect(actApi.createActivity).toHaveBeenCalledWith(
			expect.objectContaining({ format: 'SOAP' })
		)
	);
});

test('interrupted recording: discard is two-click and clears the lockout', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(recApi.getClientPendingRecording).mockResolvedValue(rec()); // status 'recording' = interrupted
	vi.mocked(recApi.discardRecording).mockReset();
	vi.mocked(recApi.discardRecording).mockResolvedValue(undefined);
	const onstate = vi.fn();
	const beforeSource = ui.sourceRevision;
	const { getByTestId } = render(RecordSession, { onstate });
	await waitFor(() => getByTestId('recording-interrupted'));
	expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(true); // rec !== null: locked out
	await fireEvent.click(getByTestId('discard-interrupted'));
	expect(recApi.discardRecording).not.toHaveBeenCalled();
	expect(getByTestId('discard-interrupted-confirm').textContent).toContain('Delete this recording');
	await fireEvent.click(getByTestId('discard-interrupted-confirm'));
	await waitFor(() => expect(recApi.discardRecording).toHaveBeenCalledWith('r1'));
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	expect(onstate).toHaveBeenCalledWith(null);
	// The recording this note's source panel would show is gone — every surface that displays
	// retained material or its absence has to re-read, or it keeps describing a recording that
	// no longer exists (the Part-C P1, from the recording-discard writer).
	await waitFor(() => expect(ui.sourceRevision).toBe(beforeSource + 1));
});

test('failed/retry recording: discard is two-click and clears the lockout', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(recApi.getClientPendingRecording).mockResolvedValue(rec({ status: 'error' }));
	vi.mocked(recApi.discardRecording).mockReset();
	vi.mocked(recApi.discardRecording).mockResolvedValue(undefined);
	const onstate = vi.fn();
	const { getByTestId } = render(RecordSession, { onstate });
	await waitFor(() => getByTestId('recording-retry'));
	await fireEvent.click(getByTestId('discard-interrupted'));
	expect(recApi.discardRecording).not.toHaveBeenCalled();
	await fireEvent.click(getByTestId('discard-interrupted-confirm'));
	await waitFor(() => expect(recApi.discardRecording).toHaveBeenCalledWith('r1'));
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	expect(onstate).toHaveBeenCalledWith(null);
});

test('client switch while recording stops the recorder; finalize still targets the bound recording', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	vi.mocked(recApi.uploadChunk).mockResolvedValue(undefined);
	vi.mocked(recApi.finalizeRecording).mockResolvedValue(rec({ status: 'ready_for_review' }));
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(1));
	ui.selectClient('c2'); // mid-recording switch
	await waitFor(() => expect(FakeMediaRecorder.instances[0].state).toBe('inactive'));
	// the finalize continuation is keyed on the RECORDING id, not the selected client
	await waitFor(() => expect(recApi.finalizeRecording).toHaveBeenCalledWith('r1'));
});

test('unmount while recording stops the recorder (mic teardown, no ghost capture)', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	vi.mocked(recApi.uploadChunk).mockResolvedValue(undefined);
	vi.mocked(recApi.finalizeRecording).mockResolvedValue(rec({ status: 'ready_for_review' }));
	vi.mocked(recApi.getSegments).mockResolvedValue([]);
	const { getByTestId, unmount } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(1));
	expect(FakeMediaRecorder.instances[0].state).toBe('recording');
	unmount();
	expect(FakeMediaRecorder.instances[0].state).toBe('inactive');
});

test("a stalled drain from a previous recording can never consume a new recording's chunks", async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({
		active: true,
		method: 'verbal',
		attested_at: '2026-07-01T00:00:00Z'
	});
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValueOnce(rec({ id: 'rA' }));
	let resolveA!: () => void;
	const blobA0 = new Blob(['A0-audio']);
	const blobB0 = new Blob(['B0-audio']);
	vi.mocked(recApi.uploadChunk).mockReturnValueOnce(
		new Promise((r) => {
			resolveA = () => r(undefined);
		})
	);
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() =>
		expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false)
	);
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(1));
	// Emit recording A's first chunk — its upload never resolves, stalling A's drain loop.
	FakeMediaRecorder.instances[0].ondataavailable?.({ data: blobA0 });
	await waitFor(() => expect(recApi.uploadChunk).toHaveBeenCalledWith('rA', 0, blobA0));

	// Client switch mid-recording: A's recorder stops; its onstop hangs awaiting the stalled
	// drain (that's expected — see the C1 test).
	ui.selectClient('c2');
	await waitFor(() => expect(FakeMediaRecorder.instances[0].state).toBe('inactive'));

	// Start a brand-new recording B on the new client while A's drain is STILL stalled.
	vi.mocked(recApi.createRecording).mockResolvedValueOnce(rec({ id: 'rB' }));
	vi.mocked(recApi.uploadChunk).mockResolvedValue(undefined); // B's uploads resolve normally
	await waitFor(() =>
		expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false)
	);
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(2));
	FakeMediaRecorder.instances[1].ondataavailable?.({ data: blobB0 });

	// Now let A's stalled upload resolve and flush microtasks — the exact moment a shared
	// upload queue would let A's stale loop consume (or discard) B's chunk.
	resolveA();
	await new Promise((r) => setTimeout(r, 0));
	await new Promise((r) => setTimeout(r, 0));

	const calls = vi.mocked(recApi.uploadChunk).mock.calls;
	// B's chunk 0 must land under recording B's own id...
	expect(calls.some((c) => c[0] === 'rB' && c[1] === 0 && c[2] === blobB0)).toBe(true);
	// ...and must never be uploaded (or silently swallowed) under A's recording id.
	expect(calls.some((c) => c[0] === 'rA' && c[2] === blobB0)).toBe(false);
});

test('revoke mid-recording stops the recorder before revoking (I-1: "at any time" is literal)', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(consentApi.revokeConsent).mockReset();
	vi.mocked(consentApi.revokeConsent).mockResolvedValue({ active: false });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec());
	vi.mocked(recApi.uploadChunk).mockResolvedValue(undefined);
	vi.mocked(recApi.finalizeRecording).mockResolvedValue(rec({ status: 'ready_for_review' }));
	vi.mocked(recApi.getSegments).mockResolvedValue([]);
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(FakeMediaRecorder.instances).toHaveLength(1));
	expect(FakeMediaRecorder.instances[0].state).toBe('recording');
	await fireEvent.click(getByTestId('consent-revoke'));
	await fireEvent.click(getByTestId('consent-revoke-confirm'));
	// the mic stops FIRST — recording must not continue past the client's withdrawal...
	expect(FakeMediaRecorder.instances[0].state).toBe('inactive');
	// ...and the revocation is logged
	await waitFor(() => expect(consentApi.revokeConsent).toHaveBeenCalledWith('c1'));
});

test('recording mime follows the actual recorder (Safari records audio/mp4), webm fallback', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(actApi.createActivity).mockResolvedValue({ id: 'a1' } as never);
	vi.mocked(recApi.createRecording).mockResolvedValue(rec({ mime_type: 'audio/mp4' }));
	FakeMediaRecorder.nextMimeType = 'audio/mp4';
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() => expect(recApi.createRecording).toHaveBeenCalledWith('a1', 'audio/mp4'));
	// note: the '' -> 'audio/webm' fallback is covered by the earlier start test, whose
	// FakeMediaRecorder reports no mimeType and still creates the recording as audio/webm
});

test('sign (notesRevision bump) re-probes and clears a purged recording (m4)', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	const approved = rec({ status: 'approved' });
	vi.mocked(recApi.getClientPendingRecording).mockResolvedValue(approved);
	vi.mocked(recApi.getSegments).mockResolvedValue([]);
	vi.mocked(recApi.getActivityRecording).mockResolvedValue(null); // purged server-side at sign
	const onstate = vi.fn();
	const { getByTestId } = render(RecordSession, { onstate });
	await waitFor(() => expect(onstate).toHaveBeenCalledWith(approved));
	expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(true);
	ui.bumpNotesRevision(); // what sign() does
	await waitFor(() => expect(recApi.getActivityRecording).toHaveBeenCalledWith('a1'));
	await waitFor(() => expect(onstate).toHaveBeenCalledWith(null));
	// no stale TranscriptReview, and record-start re-enables for the next session
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
});

test('revoke is two-click and blocks recording again', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z' });
	vi.mocked(consentApi.revokeConsent).mockReset();
	vi.mocked(consentApi.revokeConsent).mockResolvedValue({ active: false });
	const { getByTestId } = render(RecordSession, { onstate: vi.fn() });
	await waitFor(() => getByTestId('consent-reminder'));
	await fireEvent.click(getByTestId('consent-revoke'));
	expect(consentApi.revokeConsent).not.toHaveBeenCalled();
	await fireEvent.click(getByTestId('consent-revoke-confirm'));
	await waitFor(() => expect(consentApi.revokeConsent).toHaveBeenCalledWith('c1'));
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(true));
});

// ── the single-client bound on the consent record (2026-08-04) ──────────────────────────
//
// `active_consent(client_id)` gates recording on the standing consent of the ONE client whose
// file the activity belongs to, and nothing in the model can express a second participant. A
// couples or family session therefore records, encrypts and transcribes another person's voice
// with no record that they agreed — and the consent script is singular throughout, so what was
// read aloud does not cover them. Building the capability is deferred; SAYING SO is not.

const SINGLE_CLIENT_DISCLOSURE =
	'Consent is recorded for this client only. If anyone else takes part in the session, the app cannot log their consent yet — you would need to document that outside the app.';

test('the consent panel states that it records consent for one client only', async () => {
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: false });
	const { findByTestId } = render(RecordSession, { onstate: vi.fn() });
	const note = await findByTestId('consent-single-client');
	// full-string equality: a `toContain` on the first half cannot see a defect in the second,
	// and a wrapped source line would put literal whitespace into the text node
	expect(note.textContent?.replace(/\s+/g, ' ').trim()).toBe(SINGLE_CLIENT_DISCLOSURE);
});

test('the disclosure stays true: the attestation carries no second participant', async () => {
	// This is the half that matters. The sentence above is only honest while the app genuinely
	// cannot record a second person's consent, so assert the SYSTEM, not the copy: the attestation
	// request carries `method` and nothing else. When someone adds a participant, this fails and
	// the failure points at the sentence that has just become false.
	vi.mocked(consentApi.getConsent).mockResolvedValue({ active: false });
	vi.mocked(consentApi.attestConsent).mockResolvedValue({ active: true, method: 'verbal' });
	const { findByTestId } = render(RecordSession, { onstate: vi.fn() });
	await fireEvent.click(await findByTestId('consent-attest'));
	await waitFor(() => expect(consentApi.attestConsent).toHaveBeenCalled());
	const args = vi.mocked(consentApi.attestConsent).mock.calls[0];
	expect(args.length).toBe(2);                       // (clientId, method) — no third argument
	expect(typeof args[1]).toBe('string');             // a bare method, not a participant object
});

test('a RETURNING client still sees the single-client bound, with no panel to read it in', async () => {
	// The failure this guards: consent on file from months ago, a partner now in the room, and the
	// only surface that ever mentioned the limit was the first-time panel she will never see again.
	vi.mocked(consentApi.getConsent).mockResolvedValue({
		active: true, method: 'verbal', attested_at: '2026-07-01T00:00:00Z'
	});
	const { findByTestId, queryByTestId } = render(RecordSession, { onstate: vi.fn() });
	await findByTestId('consent-reminder');
	expect(queryByTestId('consent-panel')).toBeNull();      // the panel is genuinely gone
	const note = await findByTestId('consent-single-client-reminder');
	expect(note.textContent?.replace(/\s+/g, ' ').trim()).toBe(
		"Covers this client only — the app cannot log anyone else's consent yet."
	);
});
