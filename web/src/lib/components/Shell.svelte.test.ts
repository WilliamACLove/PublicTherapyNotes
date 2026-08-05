// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, waitFor, fireEvent } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import Shell from './Shell.svelte';
import { ui } from '$lib/stores/ui.svelte';
import { settings } from '$lib/stores/settings.svelte';
import * as activitiesApi from '$lib/api/activities';
import type { Activity } from '$lib/api/activities';

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));
vi.mock('$lib/api/client', () => ({
	listClients: vi.fn().mockResolvedValue([]),
	createClient: vi.fn(),
	getClient: vi.fn().mockResolvedValue({ id: 'c1', identifier: 'c1', name: '' }),
	updateClient: vi.fn()
}));
vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return { ...actual, listActivities: vi.fn().mockResolvedValue([]), getActivity: vi.fn() };
});
vi.mock('$lib/api/mindmap', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/mindmap')>();
	return {
		...actual,
		getClientMindmap: vi.fn().mockResolvedValue([]),
		getClientConnections: vi.fn().mockResolvedValue([])
	};
});

function act(over: Partial<Activity>): Activity {
	return {
		id: 'a1', client_id: 'c1', type: 'session_note', status: 'signed',
		inputs: {}, ai_draft: null, final_content: 'Body', provenance: null,
		verification: null, safety: null, format: 'PIRP', minimum_inference_tier: 1,
		created_at: '2026-07-10T10:00:00+00:00', updated_at: '2026-07-10T10:00:00+00:00',
		...over
	};
}

beforeEach(() => {
	ui.selectClient(null);
	ui.setSimpleMode(false);
	settings.modelsLoaded = true;
	vi.mocked(activitiesApi.getActivity).mockResolvedValue(act({}));
});

test('compose pane shows and OpenActivity is absent when no activity is selected', () => {
	ui.selectClient('c1');
	const { getByTestId, queryByTestId } = render(Shell);
	expect(queryByTestId('open-activity')).toBe(null);
	expect(getByTestId('compose-pane').className).not.toContain('hidden');
});

test('selecting a historical activity hides compose and mounts OpenActivity', async () => {
	ui.selectClient('c1');
	const { getByTestId, findByTestId } = render(Shell);
	ui.selectActivity('a1');
	expect(await findByTestId('open-activity')).toBeTruthy();
	await waitFor(() => expect(getByTestId('compose-pane').className).toContain('hidden'));
});

test('top bar has an About link to /about', () => {
	ui.selectClient('c1');
	const { getByTestId } = render(Shell);
	const link = getByTestId('about-link');
	expect(link.getAttribute('href')).toBe('/about');
});

test('left pane includes the ICD-10 diagnosis-code lookup', () => {
	ui.selectClient('c1');
	const { getByTestId } = render(Shell);
	expect(getByTestId('icd10-lookup')).toBeTruthy();
});

function assertIconButtonsLabeled(container: HTMLElement) {
	const iconButtons = Array.from(container.querySelectorAll('button')).filter(
		(b) => !b.textContent?.trim()
	);
	expect(iconButtons.length).toBeGreaterThan(0);
	for (const b of iconButtons) {
		expect(b.getAttribute('aria-label')).toBeTruthy();
	}
	return iconButtons;
}

test('the client mindmap opens in the center pane and replaces compose/open-note', async () => {
	const { findByTestId, queryByTestId } = render(Shell);
	ui.selectClient('c1');
	ui.openClientMindmap();
	expect(await findByTestId('client-mindmap')).toBeTruthy();
	// compose pane hidden while the client map is up
	expect(queryByTestId('compose-pane')?.className ?? '').toContain('hidden');
});

test('every icon-only button (no visible text) exposes an aria-label, in every pane state', async () => {
	ui.selectClient('c1');
	const { container, getByTestId } = render(Shell);

	// Default: both side panes open. The left pane's collapse toggle and the right
	// pane's close toggle are both icon-only, so both must carry an aria-label.
	const labeled = assertIconButtonsLabeled(container);
	expect(labeled.some((b) => b.getAttribute('aria-label') === 'Close profile panel')).toBe(true);

	// Collapse the left pane -> rail's expand toggle is icon-only.
	await fireEvent.click(container.querySelector('[aria-label="Collapse client panel"]')!);
	assertIconButtonsLabeled(container);

	// Close the right pane -> its reopen tab has visible "Profile" text, so it is
	// excluded by the icon-only filter; everything still rendered stays labeled.
	await fireEvent.click(container.querySelector('[aria-label="Close profile panel"]')!);
	expect(getByTestId('right-pane-toggle')).toBeTruthy();
	assertIconButtonsLabeled(container);
});
