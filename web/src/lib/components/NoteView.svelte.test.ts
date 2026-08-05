// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, afterEach, vi } from 'vitest';
import NoteView from './NoteView.svelte';
import { ui } from '$lib/stores/ui.svelte';
import * as api from '$lib/api/activities';
import { deleteActivity } from '$lib/api/activities';
import type { Activity } from '$lib/api/activities';
import { settings } from '$lib/stores/settings.svelte';

vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return {
		...actual,
		getActivity: vi.fn(),
		// The source panel is collapsed by default and reads nothing until it is opened, so this
		// stays unused except in the two tests that open it (fix wave, Important 1).
		getSource: vi.fn(),
		sign: vi.fn(),
		amend: vi.fn(),
		deleteActivity: vi.fn(),
		saveDraft: vi.fn()
	};
});

vi.mock('$lib/api/mindmap', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/mindmap')>();
	return { ...actual, getMindmap: vi.fn().mockResolvedValue([]), getConnections: vi.fn().mockResolvedValue([]) };
});

function act(over: Partial<Activity>): Activity {
	return {
		id: 'a1', client_id: 'c1', type: 'session_note', status: 'signed',
		inputs: {}, ai_draft: null, final_content: 'Body text',
		provenance: null, verification: null, safety: null,
		format: 'PIRP', minimum_inference_tier: 1,
		created_at: '2026-07-10T10:00:00+00:00', updated_at: '2026-07-10T10:00:00+00:00',
		...over
	};
}

/** A capture that is still here — the state in which the retention control's amend cost is
 *  actually a live choice. */
function sourceView(): api.SourceView {
	return {
		chain: { position: 1, length: 1 },
		therapist_source: {
			present: true, outcome: 'kept', at: null, scope: 'chain',
			text: 'what I typed', segments: [], held_by_versions: [], override: null
		},
		transcript: {
			present: false, outcome: 'never_existed', at: null, scope: 'activity',
			text: null, segments: [], held_by_versions: [], override: null
		}
	} as api.SourceView;
}

beforeEach(() => {
	ui.notesRevision = 0;
	vi.mocked(api.getActivity).mockResolvedValue(act({}));
	vi.mocked(api.sign).mockReset();
	vi.mocked(api.amend).mockReset();
	vi.mocked(api.saveDraft).mockResolvedValue(undefined as never);
});

test('signed: read-only, no editor, Amend available, honest data-note-status', async () => {
	const { getByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	expect(getByTestId('note-view').getAttribute('data-note-status')).toBe('signed');
	expect(queryByTestId('note-editor')).toBe(null);
	expect(await waitFor(() => getByTestId('amend-button'))).toBeTruthy();
});

test('amended: read-only, no Amend, superseded note', () => {
	const { getByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'amended' as const }
	});
	expect(getByTestId('note-view').getAttribute('data-note-status')).toBe('amended');
	expect(queryByTestId('note-editor')).toBe(null);
	expect(queryByTestId('amend-button')).toBe(null);
	expect(getByTestId('note-superseded-note')).toBeTruthy();
});

test('draft: editable with a Sign button', () => {
	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'draft' as const }
	});
	expect(getByTestId('note-view').getAttribute('data-note-status')).toBe('draft');
	expect(getByTestId('note-editor')).toBeTruthy();
	expect(getByTestId('sign-button')).toBeTruthy();
});

test('onAmended fires with the new draft id and bumps notesRevision', async () => {
	vi.mocked(api.amend).mockResolvedValue(act({ id: 'a2', status: 'draft', final_content: 'Body text' }));
	const onAmended = vi.fn();
	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const, onAmended }
	});
	await fireEvent.click(await waitFor(() => getByTestId('amend-button')));
	await waitFor(() => expect(onAmended).toHaveBeenCalledWith('a2'));
	expect(ui.notesRevision).toBeGreaterThan(0);
});

test('draft: Delete draft (with confirm) deletes, bumps sourceRevision, and returns to compose', async () => {
	vi.mocked(deleteActivity).mockResolvedValue(undefined);
	ui.selectActivity('a1');
	const beforeSource = ui.sourceRevision;
	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'draft' as const }
	});
	await fireEvent.click(getByTestId('delete-draft-button'));       // reveals confirm
	await fireEvent.click(getByTestId('delete-draft-confirm'));
	await waitFor(() => expect(deleteActivity).toHaveBeenCalledWith('a1'));
	expect(ui.selectedActivityId).toBe(null);                        // back to compose
	// Deleting the draft destroys its inputs with it, so every surface that shows retained
	// material or its absence has to re-read — without this bump they keep describing material
	// that is gone (the Part-C P1, from the draft-delete writer).
	await waitFor(() => expect(ui.sourceRevision).toBe(beforeSource + 1));
});

test('signed: no Delete draft', () => {
	const { queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	expect(queryByTestId('delete-draft-button')).toBe(null);
});

afterEach(() => {
	vi.unstubAllGlobals();
});

test('signed: Copy button present; draft: absent', () => {
	const signed = render(NoteView, {
		props: { activityId: 'a1', note: '**Plan**\nRest.', generating: false, initialStatus: 'signed' as const }
	});
	expect(signed.getByTestId('copy-note-button')).toBeTruthy();
	signed.unmount();

	const draft = render(NoteView, {
		props: { activityId: 'a1', note: '**Plan**\nRest.', generating: false, initialStatus: 'draft' as const }
	});
	expect(draft.queryByTestId('copy-note-button')).toBe(null);
});

test('signed: Copy writes both text/plain and text/html, flips to copied', async () => {
	const write = vi.fn().mockResolvedValue(undefined);
	vi.stubGlobal('ClipboardItem', class {
		items: Record<string, Blob>;
		constructor(items: Record<string, Blob>) { this.items = items; }
	});
	vi.stubGlobal('navigator', { clipboard: { write, writeText: vi.fn() } });

	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: '**Plan**\nRest.', generating: false, initialStatus: 'signed' as const }
	});
	await fireEvent.click(await waitFor(() => getByTestId('copy-note-button')));

	await waitFor(() =>
		expect(getByTestId('copy-note-button').getAttribute('data-copy-state')).toBe('copied')
	);
	expect(write).toHaveBeenCalledTimes(1);
	const item = write.mock.calls[0][0][0] as { items: Record<string, Blob> };
	expect(Object.keys(item.items)).toContain('text/plain');
	expect(Object.keys(item.items)).toContain('text/html');
});

test('signed: falls back to writeText(plain) when ClipboardItem unavailable', async () => {
	const writeText = vi.fn().mockResolvedValue(undefined);
	vi.stubGlobal('navigator', { clipboard: { writeText } }); // no `write`
	// ClipboardItem intentionally NOT stubbed -> typeof ClipboardItem === 'undefined'

	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: '**Plan**\nRest.', generating: false, initialStatus: 'signed' as const }
	});
	await fireEvent.click(await waitFor(() => getByTestId('copy-note-button')));

	await waitFor(() => expect(writeText).toHaveBeenCalledWith('Plan\nRest.'));
	expect(getByTestId('copy-note-button').getAttribute('data-copy-state')).toBe('copied');
});

test('signed: Copy button is disabled while a copy is in flight', async () => {
	let resolve: () => void;
	const writeText = vi.fn(() => new Promise<void>((r) => (resolve = r)));
	vi.stubGlobal('navigator', { clipboard: { writeText } }); // no `write`

	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: '**Plan**\nRest.', generating: false, initialStatus: 'signed' as const }
	});
	const btn = await waitFor(() => getByTestId('copy-note-button') as HTMLButtonElement);
	await fireEvent.click(btn);
	expect(btn.disabled).toBe(true); // guarded while pending — a second click can't fire a second write

	resolve!();
	await waitFor(() => expect(btn.disabled).toBe(false)); // clears once the copy settles
});

test('signed: clipboard rejection surfaces the honest error state', async () => {
	const write = vi.fn().mockRejectedValue(new Error('denied'));
	vi.stubGlobal('ClipboardItem', class {
		constructor(_items: Record<string, Blob>) {}
	});
	vi.stubGlobal('navigator', { clipboard: { write, writeText: vi.fn() } });

	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: '**Plan**\nRest.', generating: false, initialStatus: 'signed' as const }
	});
	await fireEvent.click(await waitFor(() => getByTestId('copy-note-button')));

	await waitFor(() =>
		expect(getByTestId('copy-note-button').getAttribute('data-copy-state')).toBe('error')
	);
	// The in-flight guard clears on the error path too, not just success — otherwise a
	// rejected copy would permanently disable the button.
	expect((getByTestId('copy-note-button') as HTMLButtonElement).disabled).toBe(false);
});

test('C-2: a transcript_derived activity disables the mindmap cloud picker', async () => {
	settings.modelsLoaded = true;
	settings.discovered = [
		{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 0 }] },
		{ provider: 'anthropic', tier: 4, available: true, models: [{ id: 'claude-sonnet-5', size: 0 }] }
	] as never;
	vi.mocked(api.getActivity).mockResolvedValue(act({ status: 'draft', transcript_derived: true }));
	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'draft' as const }
	});
	// wait for the activity re-fetch (which carries transcript_derived) to land
	await waitFor(() => expect(api.getActivity).toHaveBeenCalledWith('a1'));
	await fireEvent.click(await waitFor(() => getByTestId('mindmap-toggle')));
	const cloud = await waitFor(() => getByTestId('model-option-claude-sonnet-5') as HTMLOptionElement);
	await waitFor(() => expect(cloud.disabled).toBe(true));
	expect((getByTestId('model-option-gemma4:12b-mlx') as HTMLOptionElement).disabled).toBe(false);
});

// --- Fix wave, Important 5: the sign writer's `ui.bumpSourceRevision()` is guarded ---------------

test('signing bumps BOTH revisions — the note set and the source state', async () => {
	vi.mocked(api.sign).mockResolvedValue(act({ id: 'a1', status: 'signed', final_content: 'Body text' }));
	const beforeSource = ui.sourceRevision;
	const beforeNotes = ui.notesRevision;
	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'draft' as const }
	});
	// Sign is safety-gated until the activity read lands; click the real, enabled control.
	const btn = await waitFor(() => {
		const b = getByTestId('sign-button') as HTMLButtonElement;
		expect(b.disabled).toBe(false);
		return b;
	});
	await fireEvent.click(btn);
	await waitFor(() => expect(api.sign).toHaveBeenCalledWith('a1'));

	// Sign runs the retention purge server-side. Both signals fire, and they are not
	// interchangeable: without the SOURCE bump the panel, the client roll-up and the mindmaps'
	// absence copy go on claiming material that signing has just destroyed — the Part-C P1.
	await waitFor(() => expect(ui.sourceRevision).toBe(beforeSource + 1));
	expect(ui.notesRevision).toBe(beforeNotes + 1);
});

// --- Fix wave, Important 4: a failed activity read is not the pending state ----------------------

test('a failed activity read renders the honest unavailable line, never a permanent "Checking…"', async () => {
	vi.mocked(api.getActivity).mockRejectedValue(new Error('network down'));
	const { getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	const line = await waitFor(() => {
		const el = getByTestId('receipt-egress');
		expect(el.getAttribute('data-state')).toBe('unavailable');
		return el;
	});
	expect(line.textContent).toContain("Couldn't check where this note was processed.");
	expect(line.textContent).not.toContain('Checking where this note was processed…');
	expect(line.textContent).not.toContain('No model ran on this version');
});

test('a signed note whose original cannot be checked says so, without naming a cause', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ amend_checkable: false }));
	const { findByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	const notice = await findByTestId('amend-uncheckable-notice');
	// Full-string equality, not a partial toContain: the copy is the deliverable, and a
	// substring match on only the first half of the sentence would leave a defect in the
	// second half (e.g. stray source whitespace from a line-wrapped template) invisible.
	expect(notice.textContent?.trim()).toBe(
		"An amendment to this note can't be checked against the material it was written from. Amendments still work — the note will say so."
	);
	// The flag is false for several different reasons — deleted, never kept, a recording amend
	// can't read, or recorded-and-typed where part of the material IS present. Naming any cause
	// would be false in at least two of those.
	expect(notice.textContent).not.toMatch(/deleted|no longer here|removed|gone/i);
	// Calm, not an alarm.
	expect(notice.className).not.toMatch(/terracotta/);
});

test('the notice does not gate amending — one click still amends', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ amend_checkable: false }));
	vi.mocked(api.amend).mockResolvedValue(act({ id: 'a2', status: 'draft' }));
	const { findByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	await findByTestId('amend-uncheckable-notice');
	await fireEvent.click(await findByTestId('amend-button'));
	await waitFor(() => expect(api.amend).toHaveBeenCalled());
});

test('a checkable note shows no notice', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ amend_checkable: true }));
	const { findByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	await findByTestId('amend-button'); // let the fetch land before asserting an absence
	expect(queryByTestId('amend-uncheckable-notice')).toBeNull();
});

test('an uncomputed value makes no claim', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({})); // no amend_checkable key at all
	const { findByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	await findByTestId('amend-button');
	expect(queryByTestId('amend-uncheckable-notice')).toBeNull();
});

test('an amendment stamped uncheckable carries the marker', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(
		act({ provenance: { amends_id: 'p1', amend: { checked_against_original: false } } })
	);
	const { findByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	const marker = await findByTestId('amend-no-ground-truth');
	// Full-string equality, not a partial toContain — see the notice test above for why.
	expect(marker.textContent?.trim()).toBe(
		'This version was amended without a check against the material the original note was written from.'
	);
});

test('an amendment stamped checkable carries no marker', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(
		act({ provenance: { amends_id: 'p1', amend: { checked_against_original: true } } })
	);
	const { findByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	await findByTestId('amend-button');
	expect(queryByTestId('amend-no-ground-truth')).toBeNull();
});

test('an amendment from before this slice makes no claim either way', async () => {
	// Pre-slice-3 amendments have no `amend` key — neither marker nor reassurance.
	vi.mocked(api.getActivity).mockResolvedValue(act({ provenance: { amends_id: 'p1' } }));
	const { findByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	await findByTestId('amend-button');
	expect(queryByTestId('amend-no-ground-truth')).toBeNull();
});

// --- Fix wave, Important 2: the notice must not go stale against a delete on this same screen ----

test('deleting the source material under an open note makes the notice appear, with no reload', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ amend_checkable: true }));
	const { findByTestId, queryByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'signed' as const }
	});
	await findByTestId('amend-button');
	await waitFor(() => expect(api.getActivity).toHaveBeenCalled()); // the answer has actually landed
	expect(queryByTestId('amend-uncheckable-notice')).toBeNull();
	// `SourcePanel` is mounted on this same signed note with a working delete, and it bumps this
	// on success (proven in SourcePanel.svelte.test.ts, 'a successful delete bumps sourceRevision
	// so every surface re-reads'). Signing's own purge bumps it too. Either way the server's
	// answer has changed under a note that never remounted.
	vi.mocked(api.getActivity).mockResolvedValue(act({ amend_checkable: false }));
	ui.bumpSourceRevision();
	await waitFor(() => expect(queryByTestId('amend-uncheckable-notice')).not.toBeNull());
});

// --- Fix wave, Important 1: the retention control's amend cost differs on a recorded session -----

test('the retention control promises the check on a typed note...', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ status: 'draft', transcript_derived: false }));
	vi.mocked(api.getSource).mockResolvedValue(sourceView());
	const { findByTestId, getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'draft' as const }
	});
	await fireEvent.click(getByTestId('source-panel-toggle'));
	const hint = await findByTestId('source-retention-amend');
	await waitFor(() =>
		expect(hint.textContent?.trim()).toBe(
			'Keeping this lets a later amendment be checked against what you originally wrote — without it, amendments still work, just unchecked, and the note says so.'
		)
	);
});

test('...and does not promise it on a recorded one, where it would be false', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ status: 'draft', transcript_derived: true }));
	vi.mocked(api.getSource).mockResolvedValue(sourceView());
	const { findByTestId, getByTestId } = render(NoteView, {
		props: { activityId: 'a1', note: 'Body text', generating: false, initialStatus: 'draft' as const }
	});
	await fireEvent.click(getByTestId('source-panel-toggle'));
	const hint = await findByTestId('source-retention-amend');
	await waitFor(() =>
		expect(hint.textContent?.trim()).toBe(
			"Keeping this won't let a later amendment be checked against the material this note was written from — amendments still work, just unchecked, and the note says so."
		)
	);
});

// Width invariant (2026-08-01, revised). The reading column is ONE measure so nothing is ragged,
// and the mindmap graph is the single surface that BREAKS OUT of it — because legibility of a graph
// scales with width while prose does not, and the identical component already renders at 56rem when
// opened client-wide. Two silent regressions this guards:
//   1. someone "tidying" the breakout wrapper away, returning the per-note graph to two-thirds the
//      size of the client-wide one — the exact defect reported;
//   2. the viewport cap being dropped, which would let the graph force a horizontal scrollbar on a
//      laptop, where the pane is narrower than 56rem.
// jsdom computes no layout, so this asserts the class contract and does not pose as a visual test.
test('the mindmap breaks out of the reading column, and cannot overflow the viewport', async () => {
	vi.mocked(api.getActivity).mockResolvedValue(act({ status: 'signed' }));
	const { findByTestId } = render(NoteView, {
		props: {
			activityId: 'a1', note: 'Problem\nThe client presents.',
			generating: false, initialStatus: 'signed' as const
		}
	});
	const mindmap = await findByTestId('mindmap');
	const breakout = mindmap.parentElement!;
	expect(breakout.className).toContain('w-[56rem]');        // wider than the ~38rem column
	expect(breakout.className).toContain('-translate-x-1/2'); // re-centred on the narrower parent
	expect(breakout.className).toContain('max-w-[calc(100vw-3rem)]'); // never a horizontal scrollbar
});
