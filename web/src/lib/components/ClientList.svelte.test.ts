// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import ClientList from './ClientList.svelte';
import { ui } from '$lib/stores/ui.svelte';
import * as api from '$lib/api/client';
import type { Client } from '$lib/api/client';

vi.mock('$lib/api/client', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/client')>();
	return { ...actual, listClients: vi.fn(), createClient: vi.fn() };
});

function client(over: Partial<Client>): Client {
	return {
		id: 'c1',
		identifier: 'CL-1',
		name: '',
		gender: '',
		date_of_birth: null,
		start_of_care: null,
		presenting_concerns: '',
		relevant_history: '',
		presenting_symptoms: '',
		insurance_diagnosis: '',
		strengths: '',
		obstacles: '',
		long_term_goals: '',
		short_term_goals: '',
		cultural_factors: '',
		risk_assessment: '',
		additional_notes: '',
		created_at: '2026-07-01T00:00:00Z',
		updated_at: '2026-07-01T00:00:00Z',
		archived_at: null,
		...over
	};
}

/** What the server holds: the active-only answer and the include-archived answer.
 *
 * The component asks for BOTH on every fetch — the visible list comes from the one matching the
 * toggle, and the "Show archived (n)" count is the difference between them, so which clients
 * count as archived stays a server answer and is never re-derived from `archived_at` in the
 * browser. Mocking by argument (not a `mockResolvedValueOnce` queue) keeps these tests readable
 * as "this is what the server has".
 */
function serve(active: Client[], all: Client[]) {
	vi.mocked(api.listClients).mockImplementation(async (includeArchived?: boolean) =>
		includeArchived ? all : active
	);
}

/** The argument of the FIRST call made since `mark` — i.e. the request that drives the visible
 *  list, which is always issued before the subordinate count request.
 *
 *  Round-4 review, R5: `toHaveBeenLastCalledWith(...)` went vacuous once both arguments are
 *  always passed, and asserting the visible list is fetched with the right flag is the coverage
 *  those assertions carried. Call ORDER restores it: the list request is primary and goes first.
 */
function listRequestAfter(mark: number): boolean | undefined {
	return vi.mocked(api.listClients).mock.calls[mark]?.[0];
}

function callCount(): number {
	return vi.mocked(api.listClients).mock.calls.length;
}

const ACTIVE = client({ id: 'c1', identifier: 'ACTIVE', archived_at: null });
const ARCHIVED = client({ id: 'c2', identifier: 'ARCHIVED', archived_at: '2026-07-27T00:00:00Z' });

beforeEach(() => {
	ui.selectClient(null);
	ui.clientsRevision = 0;
	vi.mocked(api.listClients).mockReset();
});

test('lists clients from the unfiltered (active-only) call', async () => {
	serve([client({ id: 'c1', identifier: 'CL-1' })], [client({ id: 'c1', identifier: 'CL-1' })]);
	const { findByTestId } = render(ClientList);
	await findByTestId('client-list');
	expect(api.listClients).toHaveBeenCalledWith(false);
});

test('archived clients are hidden until asked for', async () => {
	serve([ACTIVE], [ACTIVE, ARCHIVED]);
	const { container, findByTestId } = render(ClientList);
	await findByTestId('client-list');
	expect(container.textContent).not.toContain('ARCHIVED');

	const mark = callCount();
	await fireEvent.click(await findByTestId('show-archived'));
	await waitFor(() => expect(container.textContent).toContain('ARCHIVED'));
	expect(listRequestAfter(mark)).toBe(true);
});

test('the toggle says how many archived clients there are', async () => {
	// Round-3 review, Minor 6: without the count she has no signal that anything is archived —
	// the list looks complete when it isn't.
	serve([ACTIVE], [ACTIVE, ARCHIVED]);
	const { findByTestId } = render(ClientList);
	await waitFor(() =>
		expect(findByTestId('show-archived').then((b) => b.textContent)).resolves.toMatch(
			/show archived \(1\)/i
		)
	);
});

test('the archived count is a server answer, not a guess, and disappears when it is unknown', async () => {
	vi.mocked(api.listClients).mockRejectedValue(new Error('nope'));
	const { findByTestId } = render(ClientList);
	const toggle = await findByTestId('show-archived');
	await waitFor(() => expect(toggle.textContent).toMatch(/show archived/i));
	expect(toggle.textContent).not.toMatch(/\(/);
});

test('a failed count request does not take the client list down with it', async () => {
	// Round-4 review, R4: the count is a badge on a toggle; the list is the therapist's clients.
	// Fetching them together made an unrelated failure blank the whole default view.
	vi.mocked(api.listClients).mockImplementation(async (includeArchived?: boolean) => {
		if (includeArchived) throw new Error('the include-archived call is down');
		return [ACTIVE];
	});
	const { container, findByTestId } = render(ClientList);
	await findByTestId('client-list');
	expect(container.textContent).toContain('ACTIVE');
	expect(container.textContent).not.toMatch(/could not load clients/i);
	// ...and the count it could not compute is absent rather than wrong.
	const toggle = await findByTestId('show-archived');
	await waitFor(() => expect(toggle.textContent).not.toMatch(/\(/));
});

test('an archived row stays selectable — archiving is not a soft delete of her records', async () => {
	serve([ACTIVE], [ACTIVE, ARCHIVED]);
	const { findByTestId } = render(ClientList);
	await findByTestId('client-list');

	await fireEvent.click(await findByTestId('show-archived'));

	const rows = await waitFor(() => {
		const all = document.querySelectorAll('[data-testid="client-list-item"]');
		expect(all.length).toBe(2);
		return all;
	});
	const archivedRow = Array.from(rows).find((r) => r.textContent?.includes('ARCHIVED'))!;
	await fireEvent.click(archivedRow);
	expect(ui.selectedClientId).toBe('c2');
});

test('an archive elsewhere (ui.clientsRevision bump) re-fetches without a manual reload', async () => {
	// Regression: the archive dialog tells her archiving hides the client from the list. If
	// ClientList only ever fetches on mount and on its own toggle click, that claim is false —
	// the just-archived client sits in the default view for the rest of the session.
	serve([ACTIVE], [ACTIVE]);
	const { container, findByTestId } = render(ClientList);
	await findByTestId('client-list');
	expect(container.textContent).toContain('ACTIVE');

	// c1 archived elsewhere (e.g. from ProfileEditor): the active-only answer no longer includes
	// it, and the archived answer still does.
	serve([], [ACTIVE]);
	const mark = callCount();
	ui.bumpClientsRevision();

	await waitFor(() => expect(container.textContent).not.toContain('ACTIVE'));
	expect(listRequestAfter(mark)).toBe(false);
	// ...and the toggle now advertises the client that moved out of view.
	await waitFor(() => expect(findByTestId('show-archived').then((b) => b.textContent)).resolves.toMatch(/\(1\)/));
});

test('marks an archived row distinctly from an active one', async () => {
	const archived2 = client({ id: 'c2', identifier: 'ARCHIVED-2', archived_at: '2026-07-27T00:00:00Z' });
	serve([ACTIVE], [ACTIVE, archived2]);
	const { findByTestId } = render(ClientList);
	await fireEvent.click(await findByTestId('show-archived'));
	const marker = await findByTestId('archived-marker');
	expect(marker.closest('[data-testid="client-list-item"]')?.textContent).toContain('ARCHIVED-2');
	expect(document.querySelectorAll('[data-testid="archived-marker"]').length).toBe(1);
});
