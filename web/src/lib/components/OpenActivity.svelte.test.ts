// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import OpenActivity from './OpenActivity.svelte';
import * as api from '$lib/api/activities';
import type { Activity } from '$lib/api/activities';
import { ApiError } from '$lib/api/http';

vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return { ...actual, getActivity: vi.fn() };
});

function act(over: Partial<Activity>): Activity {
	return {
		id: 'a1', client_id: 'c1', type: 'session_note', status: 'signed',
		inputs: {}, ai_draft: null, final_content: 'Hello', provenance: null,
		verification: null, safety: null, format: 'PIRP', minimum_inference_tier: 1,
		created_at: '2026-07-10T10:00:00+00:00', updated_at: '2026-07-10T10:00:00+00:00',
		...over
	};
}

beforeEach(() => {
	vi.mocked(api.getActivity).mockReset();
});

test('shows a loading state, then the fetched note with its real status', async () => {
	let resolve!: (a: Activity) => void;
	vi.mocked(api.getActivity).mockReturnValue(new Promise<Activity>((r) => { resolve = r; }));
	const { getByTestId, findByTestId } = render(OpenActivity, { props: { activityId: 'a1' } });
	expect(getByTestId('open-activity-loading')).toBeTruthy();
	resolve(act({ id: 'a1', status: 'signed' }));
	const nv = await findByTestId('note-view');
	expect(nv.getAttribute('data-note-status')).toBe('signed');
});

test('error state when the fetch fails', async () => {
	vi.mocked(api.getActivity).mockRejectedValue(new Error('nope'));
	const { findByTestId } = render(OpenActivity, { props: { activityId: 'a1' } });
	const el = await findByTestId('open-activity-error');
	const text = el.textContent?.trim();
	expect(text).toBe("Couldn't open this note.");
	expect(text).not.toContain('Could not open this note.');
});

test('error state includes detail for an ApiError', async () => {
	vi.mocked(api.getActivity).mockRejectedValue(new ApiError(404, 'not found'));
	const { findByTestId } = render(OpenActivity, { props: { activityId: 'a1' } });
	const el = await findByTestId('open-activity-error');
	const text = el.textContent?.trim();
	expect(text).toContain("Couldn't open this note.");
	expect(text).toContain('not found');
});
