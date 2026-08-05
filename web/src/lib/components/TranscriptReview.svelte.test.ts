// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import TranscriptReview from './TranscriptReview.svelte';
import type { Recording, Segment } from '$lib/api/recordings';
import * as recApi from '$lib/api/recordings';
import type { SourceView } from '$lib/api/activities';
import * as actApi from '$lib/api/activities';
import { ui } from '$lib/stores/ui.svelte';

vi.mock('$lib/api/recordings', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/recordings')>();
	return {
		...actual,
		getSegments: vi.fn(),
		patchSegment: vi.fn(),
		approveRecording: vi.fn(),
		discardRecording: vi.fn()
	};
});

// The retention-override fieldset reads the current override via `getSource` (the ONLY place
// it's served — `ActivityOut` doesn't expose it) and writes it via `setActivityRetention`.
vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return {
		...actual,
		getSource: vi.fn(),
		setActivityRetention: vi.fn()
	};
});

function sourceView(over: Partial<SourceView> = {}): SourceView {
	return {
		chain: { position: 1, length: 1 },
		therapist_source: {
			present: true, outcome: 'kept', at: null, scope: 'chain',
			text: 'what I typed', segments: [], held_by_versions: [], override: null
		},
		transcript: {
			present: true, outcome: null, at: null, scope: 'activity',
			text: null, segments: [], held_by_versions: [], override: null
		},
		...over
	} as SourceView;
}

function rec(over: Partial<Recording> = {}): Recording {
	return {
		id: 'r1',
		activity_id: 'a1',
		status: 'ready_for_review',
		mime_type: 'audio/webm',
		started_at: '2026-07-22T10:00:00Z',
		finalized_at: '2026-07-22T11:00:00Z',
		error_detail: null,
		segment_count: 2,
		...over
	};
}

const SEGS: Segment[] = [
	{ id: 's1', seq: 0, start_ms: 0, end_ms: 1500, text: 'I felt calmer this week', speaker: null, edited: false },
	{ id: 's2', seq: 1, start_ms: 1500, end_ms: 3000, text: 'we tried the breathing exercise', speaker: null, edited: false }
];

beforeEach(() => {
	vi.mocked(recApi.getSegments).mockResolvedValue(SEGS);
	vi.mocked(actApi.getSource).mockReset().mockResolvedValue(sourceView());
	vi.mocked(actApi.setActivityRetention).mockReset();
});

test('renders segments, the retained-audio player, and the honest retention line', async () => {
	const { getByTestId, getByText } = render(TranscriptReview, {
		recording: rec(),
		onchange: vi.fn()
	});
	await waitFor(() => getByText('I felt calmer this week'));
	const audio = getByTestId('transcript-audio') as HTMLAudioElement;
	expect(audio.getAttribute('src')).toBe('/api/recordings/r1/audio');
	const line = getByTestId('retention-line');
	expect(line.textContent).toContain('Audio is retained');
	expect(line.textContent).toContain('equipment you control');
	expect(line.textContent).toContain('until you approve');
});

test('editing a segment saves the correction (overwrite) and marks it corrected', async () => {
	vi.mocked(recApi.patchSegment).mockResolvedValue({ ...SEGS[0], text: 'I felt much calmer', edited: true });
	const { getByTestId, getAllByTestId } = render(TranscriptReview, {
		recording: rec(),
		onchange: vi.fn()
	});
	await waitFor(() => getAllByTestId('transcript-segment'));
	await fireEvent.click(getAllByTestId('segment-edit')[0]);
	const box = getByTestId('segment-editor') as HTMLTextAreaElement;
	box.value = 'I felt much calmer';
	await fireEvent.input(box);
	await fireEvent.click(getByTestId('segment-save'));
	await waitFor(() => expect(recApi.patchSegment).toHaveBeenCalledWith('s1', 'I felt much calmer'));
	await waitFor(() => expect(getAllByTestId('transcript-segment')[0].textContent).toContain('I felt much calmer'));
	expect(getAllByTestId('transcript-segment')[0].textContent).toContain('corrected by you');
});

test('approve is two-click, warns it deletes the audio, and reports the new state up', async () => {
	const approved = rec({ status: 'approved' });
	vi.mocked(recApi.approveRecording).mockResolvedValue(approved);
	const onchange = vi.fn();
	const { getByTestId } = render(TranscriptReview, { recording: rec(), onchange });
	await waitFor(() => getByTestId('approve-transcript'));
	await fireEvent.click(getByTestId('approve-transcript'));
	// armed — not yet called, and the confirm copy says what approval really does
	expect(recApi.approveRecording).not.toHaveBeenCalled();
	expect(getByTestId('approve-confirm').textContent?.toLowerCase()).toContain('delete');
	await fireEvent.click(getByTestId('approve-confirm'));
	await waitFor(() => expect(recApi.approveRecording).toHaveBeenCalledWith('r1'));
	expect(onchange).toHaveBeenCalledWith(approved);
});

// Round-3 review, Critical 1. This test previously asserted the approved-state line contains
// "deleted when you sign" — a flat claim the product cannot make, because sign() honors the
// resolved retention decision and a "Keep after signing" override means the transcript and its
// segments SURVIVE. The falsehood is corrected here rather than preserved: with no override set,
// the line may say where the decision comes from, never what it will be.
test('approved state: no audio player, segments still editable, no flat deletion claim', async () => {
	const { getByTestId, queryByTestId, getAllByTestId } = render(TranscriptReview, {
		recording: rec({ status: 'approved' }),
		onchange: vi.fn()
	});
	await waitFor(() => getAllByTestId('transcript-segment'));
	expect(queryByTestId('transcript-audio')).toBeNull();
	const line = getByTestId('retention-line');
	expect(line.textContent).toContain('Audio deleted');
	await waitFor(() => expect(line.textContent).toMatch(/follows your default setting/i));
	expect(line.textContent).not.toMatch(/is deleted when you sign/i);
	expect(getAllByTestId('segment-edit').length).toBeGreaterThan(0);
});

test('after approval, a KEEP override is never described as a deletion at signing', async () => {
	// The reviewer's sequence: record, set "Keep after signing", approve. Before the fix the
	// fieldset vanished and the line above it read "…is deleted when you sign the note", so the
	// last thing the product told her about her client's verbatim transcript was that it would be
	// destroyed — while the resolved decision kept it. Worst possible direction of error.
	vi.mocked(actApi.getSource).mockResolvedValue(
		sourceView({
			transcript: {
				present: true, outcome: null, at: null, scope: 'activity',
				text: null, segments: [], held_by_versions: [], override: true
			}
		})
	);
	const { getByTestId, getAllByTestId } = render(TranscriptReview, {
		recording: rec({ status: 'approved' }),
		onchange: vi.fn()
	});
	await waitFor(() => getAllByTestId('transcript-segment'));
	const line = getByTestId('retention-line');
	await waitFor(() => expect(line.textContent).toMatch(/chose to keep it/i));
	expect(line.textContent).not.toMatch(/deleted when you sign/i);
	expect(line.textContent).toContain('Audio deleted'); // the audio really is gone
});

test('after approval, a DELETE override is stated as her choice, for this note', async () => {
	vi.mocked(actApi.getSource).mockResolvedValue(
		sourceView({
			transcript: {
				present: true, outcome: null, at: null, scope: 'activity',
				text: null, segments: [], held_by_versions: [], override: false
			}
		})
	);
	const { getByTestId, getAllByTestId } = render(TranscriptReview, {
		recording: rec({ status: 'approved' }),
		onchange: vi.fn()
	});
	await waitFor(() => getAllByTestId('transcript-segment'));
	await waitFor(() =>
		expect(getByTestId('retention-line').textContent).toMatch(
			/chose to delete it when you sign this note/i
		)
	);
});

test('a failed override load makes no claim about what happens at sign', async () => {
	vi.mocked(actApi.getSource).mockRejectedValue(new Error('nope'));
	const { getByTestId, getAllByTestId } = render(TranscriptReview, {
		recording: rec({ status: 'approved' }),
		onchange: vi.fn()
	});
	await waitFor(() => getAllByTestId('transcript-segment'));
	const line = getByTestId('retention-line');
	expect(line.textContent).toMatch(/follows your retention settings/i);
	expect(line.textContent).not.toMatch(/deleted when you sign/i);
	expect(line.textContent).not.toMatch(/chose to/i);
});

test('discard is two-click, reports null up, and bumps sourceRevision', async () => {
	vi.mocked(recApi.discardRecording).mockResolvedValue(undefined);
	const onchange = vi.fn();
	const beforeSource = ui.sourceRevision;
	const { getByTestId } = render(TranscriptReview, { recording: rec(), onchange });
	await waitFor(() => getByTestId('discard-recording'));
	await fireEvent.click(getByTestId('discard-recording'));
	expect(recApi.discardRecording).not.toHaveBeenCalled();
	await fireEvent.click(getByTestId('discard-confirm'));
	await waitFor(() => expect(recApi.discardRecording).toHaveBeenCalledWith('r1'));
	expect(onchange).toHaveBeenCalledWith(null);
	// M6: this destroys source material exactly as `RecordSession.discard` does, and
	// `ui.sourceRevision` is documented as covering a recording discard.
	await waitFor(() => expect(ui.sourceRevision).toBe(beforeSource + 1));
});

test('segment-load failure is an honest error, not an empty transcript', async () => {
	vi.mocked(recApi.getSegments).mockRejectedValue(new Error('boom'));
	const { getByTestId } = render(TranscriptReview, { recording: rec(), onchange: vi.fn() });
	await waitFor(() => expect(getByTestId('transcript-error').textContent).toContain('Could not load'));
});

test('before approval, offers the three-state override for the transcript', async () => {
	const { findByTestId, getByTestId } = render(TranscriptReview, {
		recording: rec(),
		onchange: vi.fn()
	});
	expect(await findByTestId('transcript-retention-inherit')).toBeTruthy();
	expect(getByTestId('transcript-retention-keep')).toBeTruthy();
	expect(getByTestId('transcript-retention-delete')).toBeTruthy();
});

// Round-3 review, Critical 1 (second half). This test used to assert the OPPOSITE — "an approved
// recording offers no override — the decision is already made" — and it was wrong about which
// decision approval makes. Approval settles the AUDIO (it deletes the chunks); transcript
// retention is resolved at SIGN. Between approve and sign — exactly when she is reading the
// generated note — the per-session transcript override was unreachable anywhere in the product,
// while /about promises "an override for a single session". The falsehood is corrected, not
// restored.
test('an approved recording still offers the override — the transcript decision happens at sign', async () => {
	vi.mocked(actApi.setActivityRetention).mockResolvedValue({} as never);
	const { findByTestId, getByTestId, getAllByTestId } = render(TranscriptReview, {
		recording: rec({ status: 'approved' }),
		onchange: vi.fn()
	});
	await waitFor(() => getAllByTestId('transcript-segment'));
	expect(await findByTestId('transcript-retention-inherit')).toBeTruthy();
	expect(getByTestId('transcript-retention-keep')).toBeTruthy();
	expect(getByTestId('transcript-retention-delete')).toBeTruthy();
	// ...and it still writes, so this is a live control and not a decoration.
	await fireEvent.click(getByTestId('transcript-retention-keep'));
	expect(actApi.setActivityRetention).toHaveBeenCalledWith('a1', { retain_transcript: true });
});

test('choosing an override sends only that field', async () => {
	vi.mocked(actApi.setActivityRetention).mockResolvedValue({} as never);
	const { findByTestId } = render(TranscriptReview, { recording: rec(), onchange: vi.fn() });
	await fireEvent.click(await findByTestId('transcript-retention-delete'));
	expect(actApi.setActivityRetention).toHaveBeenCalledWith('a1', { retain_transcript: false });
});

test('a failed save reverts the radio and says the setting is unchanged', async () => {
	vi.mocked(actApi.setActivityRetention).mockRejectedValue(new Error('nope'));
	const { findByTestId, getByTestId } = render(TranscriptReview, {
		recording: rec(),
		onchange: vi.fn()
	});
	const del = (await findByTestId('transcript-retention-delete')) as HTMLInputElement;
	await fireEvent.click(del);
	await waitFor(() => expect(getByTestId('transcript-retention-error')).toBeTruthy());
	expect(del.checked).toBe(false);
	expect((getByTestId('transcript-retention-inherit') as HTMLInputElement).checked).toBe(true);
});

test('the transcript override does not claim an amend cost — amend never joins a transcript', async () => {
	const { findByTestId } = render(TranscriptReview, { recording: rec(), onchange: vi.fn() });
	const fieldset = await findByTestId('transcript-retention');
	expect(fieldset.textContent).not.toMatch(/checked against what you originally wrote/i);
});

// Review round 2, Finding 1: `getSource` here is a SECOND, independent fetch used only to seed
// the initial radio selection. Before the fix, the fieldset rendered unconditionally, so a
// failed fetch left `transcriptOverride` at its default `null` and rendered "Use my default" as
// checked — a specific, false claim about her stored setting, on a control that governs
// destruction of client material. These two tests cover both directions: a successful fetch
// must check the radio matching what was actually stored, and a failed one must check NO radio
// (never guess) — this second test is the one that would have caught the bug.
test('a successful retention-load checks the radio matching the stored override, not a default', async () => {
	vi.mocked(actApi.getSource).mockResolvedValue(
		sourceView({
			transcript: {
				present: true, outcome: null, at: null, scope: 'activity',
				text: null, segments: [], held_by_versions: [], override: true
			}
		})
	);
	const { findByTestId } = render(TranscriptReview, { recording: rec(), onchange: vi.fn() });
	const keep = (await findByTestId('transcript-retention-keep')) as HTMLInputElement;
	expect(keep.checked).toBe(true);
});

test('a failed retention-load renders no override selection — not a guess', async () => {
	vi.mocked(actApi.getSource).mockRejectedValue(new Error('nope'));
	const { queryByTestId, findByTestId } = render(TranscriptReview, {
		recording: rec(),
		onchange: vi.fn()
	});
	await findByTestId('transcript-retention-load-error');
	expect(queryByTestId('transcript-retention-inherit')).toBeNull();
	expect(queryByTestId('transcript-retention-keep')).toBeNull();
	expect(queryByTestId('transcript-retention-delete')).toBeNull();
});

// Review round 2, Finding 2: the hint and (were it present here) an amend-cost paragraph must be
// programmatically linked to the fieldset via aria-describedby, matching ProfileEditor's shape —
// otherwise a screen-reader user lands on "Delete when I sign" with no announcement of what it
// costs.
test('the retention fieldset links its hint via aria-describedby', async () => {
	const { findByTestId } = render(TranscriptReview, { recording: rec(), onchange: vi.fn() });
	const fieldset = await findByTestId('transcript-retention');
	const ids = (fieldset.getAttribute('aria-describedby') ?? '').split(/\s+/).filter(Boolean);
	expect(ids.length).toBeGreaterThan(0);
	const text = ids.map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
	expect(text).toMatch(/stays after you sign/i);
});
