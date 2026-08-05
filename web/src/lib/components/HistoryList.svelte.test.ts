// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import HistoryList from './HistoryList.svelte';
import { ui } from '$lib/stores/ui.svelte';
import * as api from '$lib/api/activities';
import type { Activity } from '$lib/api/activities';

vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return { ...actual, listActivities: vi.fn() };
});

function act(over: Partial<Activity>): Activity {
	return {
		id: 'a', client_id: 'c1', type: 'session_note', status: 'signed',
		inputs: { session_date: '2026-07-10' }, ai_draft: null, final_content: 'note',
		provenance: null, format: 'PIRP', minimum_inference_tier: 1,
		created_at: '2026-07-10T10:00:00+00:00', updated_at: '2026-07-10T10:00:00+00:00',
		...over
	};
}

beforeEach(() => {
	ui.selectClient(null);
	ui.notesRevision = 0;
	vi.mocked(api.listActivities).mockReset();
});

test('no client selected: prompt to pick a client, no fetch', () => {
	const { getByText } = render(HistoryList);
	expect(getByText('Select a client to see past notes.')).toBeTruthy();
	expect(api.listActivities).not.toHaveBeenCalled();
});

test('lists a client\'s notes newest session-date first', async () => {
	vi.mocked(api.listActivities).mockResolvedValue([
		act({ id: 'old', inputs: { session_date: '2026-07-05' } }),
		act({ id: 'new', inputs: { session_date: '2026-07-12' } })
	]);
	ui.selectClient('c1');
	const { findAllByTestId } = render(HistoryList);
	const rows = await findAllByTestId('history-row');
	expect(rows.length).toBe(2);
	expect(rows[0].textContent).toContain('Jul 12, 2026');
	expect(rows[1].textContent).toContain('Jul 5, 2026');
});

test('clicking a row opens that activity', async () => {
	vi.mocked(api.listActivities).mockResolvedValue([act({ id: 'a1' })]);
	ui.selectClient('c1');
	const { findByTestId } = render(HistoryList);
	await fireEvent.click(await findByTestId('history-row'));
	expect(ui.selectedActivityId).toBe('a1');
});

test('New note clears the selection back to compose', async () => {
	vi.mocked(api.listActivities).mockResolvedValue([act({ id: 'a1' })]);
	ui.selectClient('c1');
	ui.selectActivity('a1');
	const { getByTestId } = render(HistoryList);
	await fireEvent.click(getByTestId('history-new-note'));
	expect(ui.selectedActivityId).toBe(null);
});

test('amended parent groups under its head, revealed by the disclosure', async () => {
	vi.mocked(api.listActivities).mockResolvedValue([
		act({ id: 'parent', status: 'amended', created_at: '2026-07-10T10:00:00+00:00' }),
		act({ id: 'child', status: 'signed', provenance: { amends_id: 'parent' }, created_at: '2026-07-10T11:00:00+00:00' })
	]);
	ui.selectClient('c1');
	const { findByTestId, getByTestId, queryByTestId } = render(HistoryList);
	expect((await findByTestId('history-row')).getAttribute('data-status')).toBe('signed');
	expect(queryByTestId('history-row-prior')).toBe(null);

	const disclosure = getByTestId('history-disclosure');
	const controls = disclosure.getAttribute('aria-controls');
	expect(controls).toBeTruthy();
	expect(document.getElementById(controls!)).not.toBeNull(); // region exists before expansion too

	await fireEvent.click(disclosure);
	expect(getByTestId('history-row-prior').getAttribute('data-status')).toBe('amended');
	expect(document.getElementById(controls!)?.contains(getByTestId('history-row-prior'))).toBe(true);
});

test('empty state when the client has no notes', async () => {
	vi.mocked(api.listActivities).mockResolvedValue([]);
	ui.selectClient('c1');
	const { findByTestId } = render(HistoryList);
	expect(await findByTestId('history-empty')).toBeTruthy();
});

test('error state when the fetch fails', async () => {
	vi.mocked(api.listActivities).mockRejectedValue(new Error('boom'));
	ui.selectClient('c1');
	const { findByTestId } = render(HistoryList);
	expect(await findByTestId('history-error')).toBeTruthy();
});

test('switching clients while a fetch is in flight discards the stale response', async () => {
	let resolveA!: (a: Activity[]) => void;
	vi.mocked(api.listActivities)
		.mockReturnValueOnce(new Promise<Activity[]>((r) => { resolveA = r; })) // client A, in flight
		.mockResolvedValueOnce([act({ id: 'b-note', inputs: { session_date: '2026-07-20' } })]); // client B

	ui.selectClient('cA');
	const { findByTestId, queryAllByTestId } = render(HistoryList);

	ui.selectClient('cB');
	await findByTestId('history-list');

	// Resolve A's stale request late — it must not clobber B's already-rendered rows.
	resolveA([act({ id: 'a-note', inputs: { session_date: '2026-07-01' } })]);

	// Let A's .then callback (and any resulting Svelte reactivity) actually run before
	// asserting, rather than relying on waitFor's first (pre-flush) synchronous check.
	await new Promise((r) => setTimeout(r, 20));

	const rows = queryAllByTestId('history-row');
	expect(rows.length).toBe(1);
	expect(rows[0].textContent).toContain('Jul 20, 2026');
	expect(rows[0].textContent).not.toContain('Jul 1, 2026');
});

test('a notesRevision bump re-fetches', async () => {
	vi.mocked(api.listActivities).mockResolvedValue([act({ id: 'a1' })]);
	ui.selectClient('c1');
	render(HistoryList);
	await waitFor(() => expect(api.listActivities).toHaveBeenCalledTimes(1));
	ui.bumpNotesRevision();
	await waitFor(() => expect(api.listActivities).toHaveBeenCalledTimes(2));
});
