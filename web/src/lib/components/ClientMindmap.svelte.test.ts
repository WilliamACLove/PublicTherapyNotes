// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import ClientMindmap from './ClientMindmap.svelte';
import * as api from '$lib/api/mindmap';
import * as clientApi from '$lib/api/client';
import type { MindmapNode, MindmapConnection } from '$lib/api/mindmap';
import type { Client } from '$lib/api/client';
import { ui } from '$lib/stores/ui.svelte';

vi.mock('$lib/api/mindmap', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/mindmap')>();
	return {
		...actual,
		getClientMindmap: vi.fn(),
		getClientConnections: vi.fn(),
		suggestClientConnections: vi.fn(),
		resetClientLayout: vi.fn(),
		patchMindmapNode: vi.fn(),
		patchConnection: vi.fn(),
		saveNodePosition: vi.fn(),
		setClientFramework: vi.fn()
	};
});

// Slice 5b Task 3 fix (spec B2): the header picker must reflect the client's actual persisted
// `mindmap_framework` on open, not always default to 'narrative5' until touched. Mocked here (default
// resolves a narrative5 client so the existing tests below — which don't care about this fetch — are
// unaffected) so `getClient` never hits real `httpJson`/`fetch` during these component tests.
vi.mock('$lib/api/client', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/client')>();
	return {
		...actual,
		getClient: vi.fn()
	};
});

const nA: MindmapNode = {
	id: 'a', category: 'Beliefs', ai_label: 'Must be perfect', clinician_label: null,
	state: 'unconfirmed', quote: 'she must be perfect', verification_stage: 'exact',
	pos_x: null, pos_y: null, source_activity_id: 's1', session_date: '2026-07-01'
};
const nB: MindmapNode = {
	id: 'b', category: 'Strategies', ai_label: 'Avoids new things', clinician_label: null,
	state: 'unconfirmed', quote: 'she avoids new things', verification_stage: 'exact',
	pos_x: null, pos_y: null, source_activity_id: 's2', session_date: '2026-07-08'
};

const baseClient: Client = {
	id: 'c1', identifier: 'c1', name: '', gender: '', date_of_birth: null, start_of_care: null,
	presenting_concerns: '', relevant_history: '', presenting_symptoms: '', insurance_diagnosis: '',
	strengths: '', obstacles: '', long_term_goals: '', short_term_goals: '', cultural_factors: '',
	risk_assessment: '', additional_notes: '', created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
	mindmap_framework: 'narrative5', archived_at: null
};

beforeEach(() => {
	vi.mocked(api.getClientMindmap).mockReset();
	vi.mocked(api.getClientConnections).mockReset().mockResolvedValue([]);
	vi.mocked(api.suggestClientConnections).mockReset();
	vi.mocked(api.resetClientLayout).mockReset();
	vi.mocked(api.patchMindmapNode).mockReset();
	vi.mocked(clientApi.getClient).mockReset().mockResolvedValue(baseClient);
});

test('loads and renders the client aggregate graph with both sessions', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([nA, nB]);
	const { findByTestId, getAllByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	expect(await findByTestId('mindmap-graph')).toBeTruthy();
	expect(getAllByTestId('graph-node').length).toBe(2);
	expect(api.getClientMindmap).toHaveBeenCalledWith('c1');
});

test('empty state when the client has no nodes yet', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([]);
	const { findByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	expect(await findByTestId('client-mindmap-empty')).toBeTruthy();
});

test('Suggest connections calls the client-wide endpoint', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([nA, nB]);
	const conn: MindmapConnection = { id: 'x', from_node_id: 'a', to_node_id: 'b',
		from_label: 'Must be perfect', to_label: 'Avoids new things', ai_reasoning: 'r', ai_suggested: true, state: 'suggested' };
	vi.mocked(api.suggestClientConnections).mockResolvedValue([conn]);
	const { findByTestId, getByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-suggest'));
	expect(api.suggestClientConnections).toHaveBeenCalledWith('c1');
});

test('the list view shows nodes with their session-date attribution', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([nA, nB]);
	const { findByTestId, getByTestId, getAllByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	const rows = getAllByTestId('client-mindmap-node');
	expect(rows.length).toBe(2);
	expect(rows[0].textContent).toContain('2026-07-01');
});

test('the list does not falsely claim "from this session" for a node without a session date', async () => {
	const noDate: MindmapNode = { ...nA, id: 'nd', session_date: null };
	vi.mocked(api.getClientMindmap).mockResolvedValue([noDate]);
	const { findByTestId, getByTestId, getAllByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	const row = getAllByTestId('client-mindmap-node')[0];
	expect(row.textContent).not.toContain('this session');
});

test('an AI node with an empty (purged) quote shows a grey absence line, not a fabricated quote or attribution', async () => {
	const purged: MindmapNode = { ...nA, id: 'p1', quote: '', source_absence: { reason: 'deleted' } };
	vi.mocked(api.getClientMindmap).mockResolvedValue([purged]);
	const { findByTestId, getByTestId, getAllByTestId, queryByTestId } = render(ClientMindmap, {
		props: { clientId: 'c1' }
	});
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	const row = getAllByTestId('client-mindmap-node')[0];
	expect(row.textContent).not.toContain('from session');
	expect(row.querySelector('blockquote')).toBeNull();
	const absence = await findByTestId('client-mindmap-quote-absent');
	expect(absence.textContent).toMatch(/has been deleted/i);
	expect(absence.textContent).not.toMatch(/when you signed/i);
	expect(queryByTestId('mindmap-node-weight')).toBeNull();
});

// Task 12: delete-on-demand (this slice) makes "deleted when you signed" false in a reachable
// case — a quote can be destroyed weeks after signing, not only at sign time. The node card
// cannot name the specific act or date either (see `$lib/mindmap/absence` for why).
test('a quote destroyed by delete-on-demand is not described as deleted at signing', async () => {
	const purged: MindmapNode = { ...nA, id: 'p2', quote: '', source_absence: { reason: 'deleted' } };
	vi.mocked(api.getClientMindmap).mockResolvedValue([purged]);
	const { findByTestId, getByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	const absence = await findByTestId('client-mindmap-quote-absent');
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

test('an unknown absence reason makes no claim about what happened', async () => {
	const purged: MindmapNode = { ...nA, id: 'p3', quote: '', source_absence: { reason: 'unknown' } };
	vi.mocked(api.getClientMindmap).mockResolvedValue([purged]);
	const { findByTestId, getByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	const absence = await findByTestId('client-mindmap-quote-absent');
	expect(absence.textContent).not.toMatch(/deleted/i);
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

test('a clinician-authored node never reports a deletion', async () => {
	const manual: MindmapNode = { ...nA, id: 'm1', origin: 'clinician', quote: '', clinician_label: 'Wants stability' };
	vi.mocked(api.getClientMindmap).mockResolvedValue([manual]);
	const { findByTestId, getByTestId, queryByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	await findByTestId('client-mindmap-node');
	expect(queryByTestId('client-mindmap-quote-absent')).toBeNull();
});

test('Edit label in the client list sends the clinician text and drops the AI marker', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([nA]);
	vi.mocked(api.patchMindmapNode).mockResolvedValue({ ...nA, clinician_label: 'Fears failure' });
	const { findByTestId, getByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));

	await fireEvent.click(getByTestId('client-mindmap-edit-label-toggle'));
	const input = (await findByTestId('client-mindmap-label-input')) as HTMLInputElement;
	expect(input.value).toBe('Must be perfect'); // pre-filled with the displayed label
	await fireEvent.input(input, { target: { value: 'Fears failure' } });
	await fireEvent.click(getByTestId('client-mindmap-label-save'));

	expect(api.patchMindmapNode).toHaveBeenCalledWith('a', { clinician_label: 'Fears failure' });
	const label = await findByTestId('client-mindmap-node-label');
	expect(label.textContent).toContain('Fears failure');
	expect(label.getAttribute('data-ai-suggested')).toBe('false');
});

test('Edit label with an empty value is a no-op (client list)', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([nA]);
	const { findByTestId, getByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	await fireEvent.click(getByTestId('client-mindmap-edit-label-toggle'));
	const input = await findByTestId('client-mindmap-label-input');
	await fireEvent.input(input, { target: { value: '  ' } });
	await fireEvent.click(getByTestId('client-mindmap-label-save'));
	expect(api.patchMindmapNode).not.toHaveBeenCalled();
});

test('the framework picker shows the presets and sets the client framework on change', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([]);
	vi.mocked(api.setClientFramework).mockResolvedValue({});
	const { findByTestId } = render(ClientMindmap, { props: { clientId: 'c1', clientFramework: 'narrative5' } });
	const picker = (await findByTestId('client-mindmap-framework')) as HTMLSelectElement;
	expect([...picker.options].map((o) => o.value)).toEqual(['narrative5', 'cbt']);
	await fireEvent.change(picker, { target: { value: 'cbt' } });
	expect(api.setClientFramework).toHaveBeenCalledWith('c1', 'cbt');
});

test('the default preset is labelled "Narrative 5" — no competitor brand name renders', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([]);
	const { findByTestId } = render(ClientMindmap, { props: { clientId: 'c1', clientFramework: 'narrative5' } });
	const picker = (await findByTestId('client-mindmap-framework')) as HTMLSelectElement;
	expect([...picker.options].map((o) => o.textContent?.trim())).toEqual(['Narrative 5', 'CBT']);
	// (a brand-name guard from the private repository is omitted here: asserting a
	// string is absent requires naming it, which is what this snapshot avoids)
});

test('spec B2: the picker reflects the client\'s persisted framework on open, not just the default prop', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([]);
	vi.mocked(clientApi.getClient).mockResolvedValue({ ...baseClient, mindmap_framework: 'cbt' });
	// Deliberately NOT passing clientFramework — the caller (Shell.svelte) doesn't know the
	// client's real framework either, so the component must self-fetch it (mirrors NoteView.svelte).
	const { findByTestId } = render(ClientMindmap, { props: { clientId: 'c1' } });
	const picker = await findByTestId('client-mindmap-framework');
	await vi.waitFor(() => {
		expect((picker as HTMLSelectElement).value).toBe('cbt');
	});
	expect(clientApi.getClient).toHaveBeenCalledWith('c1');
});

// --- Task 4: re-read node-absence state when source material changes elsewhere -----------------

test('a source change re-reads the nodes without blanking the map to a skeleton', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([nA]);
	const { getByTestId, findByTestId, queryByTestId, findByText } = render(ClientMindmap, {
		props: { clientId: 'c1' }
	});
	await findByTestId('mindmap-graph');
	await fireEvent.click(getByTestId('client-mindmap-view-list'));
	await findByTestId('client-mindmap-node');

	// The refresh is deliberately held open (a deferred promise, not a resolved mock) so the test
	// can observe the genuinely in-flight state, rather than a same-tick assertion that would pass
	// whether or not a skeleton flashed.
	let resolveRefresh: (nodes: MindmapNode[]) => void = () => {};
	vi.mocked(api.getClientMindmap).mockImplementation(
		() => new Promise<MindmapNode[]>((resolve) => { resolveRefresh = resolve; })
	);
	ui.bumpSourceRevision();
	await waitFor(() => expect(api.getClientMindmap).toHaveBeenCalledTimes(2));

	// The existing content stays mounted while the refresh is in flight — a full-surface loading
	// skeleton every time she signs a note in another pane is its own defect.
	expect(queryByTestId('client-mindmap-loading')).toBeNull();
	expect(await findByTestId('client-mindmap-node')).toBeTruthy();

	resolveRefresh([{ ...nA, quote: '', source_absence: { reason: 'deleted' } }]);
	await findByText('The material this was drawn from has been deleted.');
});
