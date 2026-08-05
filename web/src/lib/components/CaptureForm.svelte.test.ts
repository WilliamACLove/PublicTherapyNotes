// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { tick } from 'svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import CaptureForm from './CaptureForm.svelte';
import { ui } from '$lib/stores/ui.svelte';
import { settings } from '$lib/stores/settings.svelte';
import * as api from '$lib/api/activities';
import type { Activity } from '$lib/api/activities';
import { transcribeAudio } from '$lib/api/transcription';

vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return {
		...actual,
		createActivity: vi.fn(),
		getActivity: vi.fn(),
		generate: vi.fn(),
		updateActivityInputs: vi.fn()
	};
});

vi.mock('$lib/api/transcription', () => ({ transcribeAudio: vi.fn() }));

vi.mock('$lib/api/consent', () => ({
	getConsent: vi.fn().mockResolvedValue({ active: false }),
	attestConsent: vi.fn(),
	revokeConsent: vi.fn()
}));
vi.mock('$lib/api/recordings', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/recordings')>();
	return {
		...actual,
		getClientPendingRecording: vi.fn().mockResolvedValue(null),
		getSegments: vi.fn().mockResolvedValue([]),
		createRecording: vi.fn(),
		uploadChunk: vi.fn(),
		finalizeRecording: vi.fn(),
		discardRecording: vi.fn()
	};
});

class FakeMediaRecorder {
	ondataavailable: ((e: { data: Blob }) => void) | null = null;
	onstop: (() => void) | null = null;
	state = 'inactive';
	constructor(public stream: unknown) {}
	start() {
		this.state = 'recording';
	}
	stop() {
		this.state = 'inactive';
		this.ondataavailable?.({ data: new Blob(['x'], { type: 'audio/webm' }) });
		this.onstop?.();
	}
}

function act(over: Partial<Activity>): Activity {
	return {
		id: 'a1', client_id: 'c1', type: 'session_note', status: 'draft',
		inputs: {}, ai_draft: null, final_content: null, provenance: null,
		verification: null, safety: null, format: 'PIRP', minimum_inference_tier: 1,
		created_at: '2026-07-10T10:00:00+00:00', updated_at: '2026-07-10T10:00:00+00:00',
		...over
	};
}

async function* oneChunk() {
	yield { type: 'chunk', text: 'Generated body' } as const;
}

beforeEach(() => {
	ui.selectClient(null);
	ui.notesRevision = 0;
	settings.modelsLoaded = true; // stop ModelPicker's onMount from fetching
	settings.defaultModel = 'gemma4:12b-mlx'; // undo the cloud-pin test's mutation of the shared singleton
	settings.discovered = [];
	vi.mocked(api.getActivity).mockResolvedValue(act({}));
	vi.mocked(api.createActivity).mockReset();
	vi.mocked(api.generate).mockReset();
	vi.mocked(transcribeAudio).mockReset();
	vi.stubGlobal('MediaRecorder', FakeMediaRecorder as never);
	Object.assign(navigator, {
		mediaDevices: { getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: vi.fn() }] }) }
	});
});

test('generating bumps notesRevision and stays in compose (no history selection)', async () => {
	vi.mocked(api.createActivity).mockResolvedValue(act({ id: 'a1' }));
	vi.mocked(api.generate).mockReturnValue(oneChunk());
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'Session happened.' } });
	await fireEvent.click(getByTestId('generate-button'));
	await waitFor(() => expect(api.createActivity).toHaveBeenCalled());
	await waitFor(() => expect(ui.notesRevision).toBeGreaterThan(0));
	expect(ui.selectedActivityId).toBe(null);
});

test('dictation records, transcribes, and appends the text to the capture field', async () => {
	vi.mocked(transcribeAudio).mockResolvedValue({ text: 'transcribed words' });
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	await fireEvent.click(getByTestId('dictate-toggle')); // start
	await fireEvent.click(getByTestId('dictate-toggle')); // stop -> transcribe
	expect(transcribeAudio).toHaveBeenCalled();
	const ta = getByTestId('capture-text') as HTMLTextAreaElement;
	await waitFor(() => expect(ta.value).toMatch(/transcribed words/));
});

test('discards a dictation transcript if the client changed before it resolved (no cross-client leak)', async () => {
	let resolveTranscribe!: (v: { text: string }) => void;
	vi.mocked(transcribeAudio).mockReturnValue(
		new Promise((r) => {
			resolveTranscribe = r;
		})
	);
	ui.selectClient('clientA');
	const { getByTestId, findByTestId } = render(CaptureForm);
	await fireEvent.click(getByTestId('dictate-toggle')); // start recording as client A
	await fireEvent.click(getByTestId('dictate-toggle')); // stop -> transcribing (still in flight)

	// The clinician switches to client B before the transcript comes back.
	ui.selectClient('clientB');
	await findByTestId('capture-text'); // let the client-switch $effect run and reset the form

	// Client A's transcript resolves late — it must not land in client B's field.
	resolveTranscribe({ text: 'client A transcript' });
	await new Promise((r) => setTimeout(r, 20));

	const ta = getByTestId('capture-text') as HTMLTextAreaElement;
	expect(ta.value).not.toContain('client A transcript');
	expect(ta.value).toBe('');
});

test('an empty transcript shows a "no speech detected" note and leaves the capture text unchanged', async () => {
	vi.mocked(transcribeAudio).mockResolvedValue({ text: '' });
	ui.selectClient('c1');
	const { getByTestId, queryByTestId } = render(CaptureForm);
	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'Existing notes.' } });
	expect(queryByTestId('dictate-no-speech')).toBeNull();
	await fireEvent.click(getByTestId('dictate-toggle')); // start
	await fireEvent.click(getByTestId('dictate-toggle')); // stop -> transcribe (empty result)
	await waitFor(() => expect(getByTestId('dictate-no-speech')).toBeTruthy());
	const ta = getByTestId('capture-text') as HTMLTextAreaElement;
	expect(ta.value).toBe('Existing notes.');
});

test('a transcription failure shows an honest error and leaves the capture text unchanged', async () => {
	vi.mocked(transcribeAudio).mockRejectedValue(new Error('boom'));
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'Existing notes.' } });
	await fireEvent.click(getByTestId('dictate-toggle')); // start
	await fireEvent.click(getByTestId('dictate-toggle')); // stop -> transcribe (fails)
	await waitFor(() => expect(getByTestId('dictate-error')).toBeTruthy());
	const ta = getByTestId('capture-text') as HTMLTextAreaElement;
	expect(ta.value).toBe('Existing notes.');
});

test('generate with an approved recording reuses its activity and PUTs the typed inputs', async () => {
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'approved', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 2
	});
	const acts = await import('$lib/api/activities');
	vi.mocked(acts.updateActivityInputs).mockResolvedValue(act({ id: 'a-rec' }));
	vi.mocked(acts.generate).mockReturnValue(oneChunk());
	vi.mocked(acts.getActivity).mockResolvedValue(act({ id: 'a-rec' }));
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'typed notes' } });
	await waitFor(() => expect((getByTestId('generate-button') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('generate-button'));
	await waitFor(() => expect(acts.updateActivityInputs).toHaveBeenCalledWith('a-rec', expect.objectContaining({ text: 'typed notes' })));
	expect(acts.createActivity).not.toHaveBeenCalled();
	await waitFor(() => expect(acts.generate).toHaveBeenCalledWith('a-rec', expect.anything()));
});

test('recording-only session: generate works with empty capture text', async () => {
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'approved', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 2
	});
	const acts = await import('$lib/api/activities');
	vi.mocked(acts.updateActivityInputs).mockResolvedValue(act({ id: 'a-rec' }));
	vi.mocked(acts.generate).mockReturnValue(oneChunk());
	vi.mocked(acts.getActivity).mockResolvedValue(act({ id: 'a-rec' }));
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	// No text typed at all — the recording is the sole source.
	await waitFor(() => expect((getByTestId('generate-button') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('generate-button'));
	await waitFor(() => expect(acts.updateActivityInputs).toHaveBeenCalledWith('a-rec', expect.objectContaining({ text: '' })));
	expect(acts.createActivity).not.toHaveBeenCalled();
	await waitFor(() => expect(acts.generate).toHaveBeenCalledWith('a-rec', expect.anything()));
});

test('changing FormatPicker before record-start threads the chosen format into the recorded activity (I4)', async () => {
	const { getConsent } = await import('$lib/api/consent');
	vi.mocked(getConsent).mockResolvedValue({
		active: true,
		method: 'verbal',
		attested_at: '2026-07-01T00:00:00Z'
	});
	const recApi = await import('$lib/api/recordings');
	// No pending recording from an earlier test's mock should leak in here (RecordSession
	// probes this on mount and would otherwise start already locked into someone else's rec).
	vi.mocked(recApi.getClientPendingRecording).mockResolvedValue(null);
	vi.mocked(recApi.createRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a1', status: 'recording', mime_type: 'audio/webm',
		started_at: '', finalized_at: null, error_detail: null, segment_count: 0
	});
	vi.mocked(api.createActivity).mockResolvedValue(act({ id: 'a1' }));
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	await fireEvent.click(getByTestId('format-option-SOAP')); // the clinician's current pick
	await waitFor(() => expect((getByTestId('record-start') as HTMLButtonElement).disabled).toBe(false));
	await fireEvent.click(getByTestId('record-start'));
	await waitFor(() =>
		expect(api.createActivity).toHaveBeenCalledWith(expect.objectContaining({ format: 'SOAP' }))
	);
	// FormatPicker freezes for the life of the recording so its displayed value stays truthful.
	expect((getByTestId('format-option-PIRP') as HTMLButtonElement).disabled).toBe(true);
});

test('generate is blocked with an honest hint while a transcript awaits review', async () => {
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'ready_for_review', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 2
	});
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'typed notes' } });
	await waitFor(() => getByTestId('record-pending-hint'));
	expect((getByTestId('generate-button') as HTMLButtonElement).disabled).toBe(true);
});

test('a recorded-session note is pinned to a LOCAL model even when the workspace default is cloud', async () => {
	// The exact Part-C scenario: workspace default is a cloud model.
	settings.defaultModel = 'glm-5.2:cloud';
	settings.discovered = [
		{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 0 }] },
		{ provider: 'ollama_cloud', tier: 3, available: true, models: [{ id: 'glm-5.2:cloud', size: 0 }] }
	];
	settings.modelsLoaded = true;
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'approved', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 2
	});
	const acts = await import('$lib/api/activities');
	vi.mocked(acts.updateActivityInputs).mockResolvedValue(act({ id: 'a-rec' }));
	vi.mocked(acts.generate).mockReturnValue(oneChunk());
	vi.mocked(acts.getActivity).mockResolvedValue(act({ id: 'a-rec' }));
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	// wait for the recording to be probed in and the pin effect to run
	await waitFor(() => getByTestId('recording-local-only-notice'));
	await fireEvent.click(getByTestId('generate-button'));
	// generate must be called with a LOCAL model, never the cloud default
	await waitFor(() => expect(acts.generate).toHaveBeenCalled());
	const modelArg = vi.mocked(acts.generate).mock.calls[0][1] as string;
	expect(modelArg).toBe('gemma4:12b-mlx');
});

test('the upfront local-only notice shows whenever a recording exists', async () => {
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'ready_for_review', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 1
	});
	ui.selectClient('c1');
	const { getByTestId } = render(CaptureForm);
	const notice = await waitFor(() => getByTestId('recording-local-only-notice'));
	expect(notice.textContent).toContain('your own equipment');
	expect(notice.textContent).not.toContain('never leaves your computer');
});

test('a 409 on generate with a recording shows a CALM notice, not the red error', async () => {
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'approved', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 2
	});
	const acts = await import('$lib/api/activities');
	vi.mocked(acts.updateActivityInputs).mockResolvedValue(act({ id: 'a-rec' }));
	const { ApiError } = await import('$lib/api/http');
	// generate() throws a 409 carrying the server's actual cloud-pin refusal detail
	// (services/api/app/activities.py:198) — the discriminator the fix keys on.
	vi.mocked(acts.generate).mockImplementation(() => {
		throw new ApiError(
			409,
			'POST /api/... failed (409): "..."',
			'this note is built from a session recording — it stays on equipment you control, so cloud models are unavailable'
		);
	});
	ui.selectClient('c1');
	const { getByTestId, queryByTestId } = render(CaptureForm);
	await waitFor(() => getByTestId('generate-button'));
	await fireEvent.click(getByTestId('generate-button'));
	const calm = await waitFor(() => getByTestId('recording-cloud-notice'));
	expect(calm.textContent).toContain('written on your own equipment');
	expect(queryByTestId('generate-error')).toBeNull(); // NOT the terracotta path
});

test('a non-cloud 409 (signed note) shows the honest error, not the calm cloud notice', async () => {
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue({
		id: 'r1', activity_id: 'a-rec', status: 'approved', mime_type: 'audio/webm',
		started_at: '', finalized_at: '', error_detail: null, segment_count: 2
	});
	const acts = await import('$lib/api/activities');
	const { ApiError } = await import('$lib/api/http');
	// updateActivityInputs (the PUT that runs before generate) 409s because the note was
	// signed out-of-band — NOT a cloud-pin refusal. This must surface honestly, never as
	// the calm "cloud models aren't available" notice.
	vi.mocked(acts.updateActivityInputs).mockImplementation(() => {
		throw new ApiError(409, 'PUT /api/... failed (409): "signed notes are immutable"', 'signed notes are immutable');
	});
	ui.selectClient('c1');
	const { getByTestId, queryByTestId } = render(CaptureForm);
	await waitFor(() => getByTestId('generate-button'));
	await fireEvent.click(getByTestId('generate-button'));
	const error = await waitFor(() => getByTestId('generate-error'));
	expect(error.textContent).toContain('signed notes are immutable');
	expect(queryByTestId('recording-cloud-notice')).toBeNull();
});

// --- Fix wave, Important 2: a THROWN mid-stream error must not leave a partial note on screen ---

// The API returns before writing provenance when generation fails, so a note mounted here would
// carry model-generated text under a receipt asserting "No model ran on this version." — a positive
// false claim understating egress. The error-EVENT branch already clears both; this is the same
// requirement for an error thrown out of the `for await` (fetch body aborting, API dying
// mid-stream).
test('a thrown mid-stream error drops the partial note instead of showing it under a false receipt', async () => {
	vi.mocked(api.createActivity).mockResolvedValue(act({ id: 'a1' }));
	vi.mocked(api.generate).mockReturnValue(
		(async function* () {
			yield { type: 'chunk', text: 'Partial model-written body' } as const;
			throw new Error('stream aborted');
		})()
	);
	ui.selectClient('c1');
	const { getByTestId, queryByTestId, container } = render(CaptureForm);
	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'Session happened.' } });
	await fireEvent.click(getByTestId('generate-button'));

	await waitFor(() => getByTestId('generate-error'));
	expect(queryByTestId('note-view')).toBeNull();
	expect(container.textContent).not.toContain('Partial model-written body');
	expect(container.textContent).not.toContain('No model ran on this version.');
});

// Resurrection pin (2026-08-01), fix wave (2026-08-02). CaptureForm stays mounted-hidden to
// PRESERVE the typed capture across navigation — which is exactly what makes a delete undoable
// by accident: her text is still in browser state, so the next Generate writes it back onto a
// row stamped "You deleted this". A receipt that a later keystroke silently falsifies is worse
// than no receipt. The bump now carries WHICH activity it concerns (`ui.bumpSourceRevision`'s
// `activityId` param) — this test proves the narrow clear fires when the bump names the very
// activity this form is holding.
test('a source deletion clears the preserved capture when the bump names this activity', async () => {
	// Explicit, not relying on ordering: earlier recording-flow tests leave
	// `getClientPendingRecording`/`updateActivityInputs` stubbed for THEIR scenario, and neither
	// is reset in the shared `beforeEach` — without restating them here this test's pass/fail
	// would depend on which tests ran before it.
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue(null);
	vi.mocked(api.updateActivityInputs).mockReset();
	vi.mocked(api.createActivity).mockResolvedValue(act({ id: 'a1' }));
	vi.mocked(api.generate).mockReturnValue(oneChunk());
	ui.selectClient('client-1');
	const { getByTestId } = render(CaptureForm);

	const box = getByTestId('capture-text') as HTMLTextAreaElement;
	await fireEvent.input(box, { target: { value: 'she described the argument' } });
	await fireEvent.click(getByTestId('generate-button'));
	await waitFor(() => getByTestId('note-view'));
	expect((getByTestId('capture-text') as HTMLTextAreaElement).value).toBe(
		'she described the argument'
	);

	ui.bumpSourceRevision('a1');
	await tick();

	expect((getByTestId('capture-text') as HTMLTextAreaElement).value).toBe('');
});

// Fix wave (2026-08-02): the blast-radius bound. `sourceRevision` is bumped by six unrelated
// actions — sign, draft delete, recording discard, transcript discard, bulk delete, profile
// edit — most of which name a DIFFERENT activity than the one open in this form, or none at
// all. Before this fix, routing every bump through the component's full reset effect
// unmounted the mounted `NoteView` (dropping a note the confirm had just promised would stay,
// or a just-signed note off screen) and wiped typed capture that exists nowhere but this
// browser. This is the test that would have caught that regression.
test('a bump naming a different (or no) activity leaves the typed capture and the mounted note intact', async () => {
	// See the previous test for why these are restated explicitly.
	// A different id from the previous test's activity ('a1') is deliberate: `ui` is a module
	// singleton the previous test left with `sourceRevisionActivityId: 'a1'`, and this test's own
	// bumps below target 'some-other-activity'/none — none of which should ever equal what THIS
	// form holds. Reusing 'a1' here would make the assertion accidentally pass/fail on leftover
	// global state instead of on this test's own bumps.
	const { getClientPendingRecording } = await import('$lib/api/recordings');
	vi.mocked(getClientPendingRecording).mockResolvedValue(null);
	vi.mocked(api.updateActivityInputs).mockReset();
	vi.mocked(api.createActivity).mockResolvedValue(act({ id: 'a2' }));
	vi.mocked(api.generate).mockReturnValue(oneChunk());
	ui.selectClient('client-2');
	const { getByTestId, queryByTestId } = render(CaptureForm);

	await fireEvent.input(getByTestId('capture-text'), { target: { value: 'still here' } });
	await fireEvent.click(getByTestId('generate-button'));
	await waitFor(() => getByTestId('note-view'));

	ui.bumpSourceRevision('some-other-activity');
	await tick();
	expect((getByTestId('capture-text') as HTMLTextAreaElement).value).toBe('still here');
	expect(queryByTestId('note-view')).not.toBeNull();

	ui.bumpSourceRevision();
	await tick();
	expect((getByTestId('capture-text') as HTMLTextAreaElement).value).toBe('still here');
	expect(queryByTestId('note-view')).not.toBeNull();
});
