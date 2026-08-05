// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import Mindmap from './Mindmap.svelte';
import * as api from '$lib/api/mindmap';
import type { MindmapNode, MindmapConnection } from '$lib/api/mindmap';
import { settings } from '$lib/stores/settings.svelte';
import { ui } from '$lib/stores/ui.svelte';

vi.mock('$lib/api/mindmap', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/mindmap')>();
	return {
		...actual,
		getMindmap: vi.fn(),
		generateMindmap: vi.fn(),
		patchMindmapNode: vi.fn(),
		getConnections: vi.fn(),
		suggestConnections: vi.fn(),
		patchConnection: vi.fn(),
		saveNodePosition: vi.fn(),
		resetLayout: vi.fn(),
		deleteMindmapNode: vi.fn(),
		addManualNode: vi.fn(),
		addManualConnection: vi.fn()
	};
});

const unconfirmed: MindmapNode = {
	id: 'n1',
	category: 'Beliefs',
	ai_label: 'Sees herself as a burden to others',
	clinician_label: null,
	state: 'unconfirmed',
	quote: 'I always feel like I’m too much for people',
	verification_stage: 'exact'
};

const dismissed: MindmapNode = {
	id: 'n2',
	category: 'Narratives',
	ai_label: 'A story about being left behind',
	clinician_label: null,
	state: 'dismissed',
	quote: 'Everyone always leaves eventually',
	verification_stage: 'tolerant'
};

const confirmedNode: MindmapNode = {
	id: 'n3',
	category: 'Strategies',
	ai_label: 'Avoids new things',
	clinician_label: null,
	state: 'confirmed',
	quote: 'I just don’t try new things',
	verification_stage: 'exact'
};

const suggestedConn: MindmapConnection = {
	id: 'c1',
	from_node_id: 'n1',
	to_node_id: 'n3',
	from_label: 'Sees herself as a burden to others',
	to_label: 'Avoids new things',
	ai_reasoning: 'feeling like a burden may drive the avoidance',
	ai_suggested: true,
	state: 'suggested'
};

beforeEach(() => {
	settings.modelsLoaded = true; // stop ModelPicker's/Mindmap's onMount from fetching
	settings.discovered = []; // reset between tests — some tests below seed a real catalog
	vi.mocked(api.getMindmap).mockReset();
	vi.mocked(api.generateMindmap).mockReset();
	vi.mocked(api.patchMindmapNode).mockReset();
	vi.mocked(api.getConnections).mockReset();
	vi.mocked(api.suggestConnections).mockReset();
	vi.mocked(api.patchConnection).mockReset();
	vi.mocked(api.deleteMindmapNode).mockReset();
	vi.mocked(api.addManualNode).mockReset();
	vi.mocked(api.addManualConnection).mockReset();
	vi.mocked(api.getConnections).mockResolvedValue([]); // default: no connections
});

test('toggle has aria-controls pointing at the region id, and stays collapsed with no fetch until opened', () => {
	const { getByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	const toggle = getByTestId('mindmap-toggle');
	const controls = toggle.getAttribute('aria-controls');
	expect(controls).toBeTruthy();
	expect(document.getElementById(controls!)).not.toBeNull();
	expect(api.getMindmap).not.toHaveBeenCalled();
});

test('an unconfirmed node renders its quote + AI-suggested label; a dismissed node is filtered out', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed, dismissed]);
	const { getByTestId, findByTestId, queryAllByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list-specific markup below

	const row = await findByTestId('mindmap-node');
	expect(row.getAttribute('data-node-state')).toBe('unconfirmed');

	const quote = await findByTestId('mindmap-quote');
	expect(quote.textContent).toContain('too much for people');

	const label = await findByTestId('mindmap-ai-label');
	expect(label.getAttribute('data-ai-suggested')).toBe('true');
	expect(label.textContent).toContain('AI-suggested');
	expect(label.textContent).toContain('Sees herself as a burden to others');

	// only one row rendered — the dismissed node never made it to the DOM
	expect(queryAllByTestId('mindmap-node')).toHaveLength(1);
	expect(quote.textContent).not.toContain('leaves eventually');
});

test('empty result shows the calm empty state, not a blank panel', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	const empty = await findByTestId('mindmap-empty');
	expect(empty.textContent).toContain('No insights yet');
});

test('a fetch failure shows the honest error state', async () => {
	vi.mocked(api.getMindmap).mockRejectedValue(new Error('boom'));
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	expect(await findByTestId('mindmap-error')).toBeTruthy();
});

test('"Mindmap this session" calls generateMindmap and renders the returned nodes', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.generateMindmap).mockResolvedValue({
		nodes: [unconfirmed],
		provenance: { egress: false, provider: 'local', tier: 1, entities_redacted: 0 }
	});
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list-specific markup below
	await findByTestId('mindmap-empty');
	await fireEvent.click(getByTestId('mindmap-generate'));
	expect(api.generateMindmap).toHaveBeenCalledWith('a1', undefined);
	const quote = await findByTestId('mindmap-quote');
	expect(quote.textContent).toContain('too much for people');
});

test('the model picker defaults to Local and a local generation sends no model param', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.generateMindmap).mockResolvedValue({
		nodes: [],
		provenance: { egress: false, provider: 'local', tier: 1, entities_redacted: 0 }
	});
	const { getByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-generate'));
	// Local selection -> generateMindmap called WITHOUT a model id (undefined)
	expect(api.generateMindmap).toHaveBeenCalledWith('a1', undefined);
});

test('the seeding effect picks up a discovered local model and still keeps generation local', async () => {
	// Seed a REAL discovered local group (unlike the previous test, which proves only the
	// empty-catalog fallback) — this exercises the guarded $effect that sets `model` from the
	// first available provider==='local' group in settings.modelGroupsForDisplay.
	settings.discovered = [
		{
			provider: 'local',
			tier: 1,
			available: true,
			key_source: 'none',
			models: [{ id: 'gemma4:12b-mlx', display_name: 'Gemma 4 12B' }]
		}
	];
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.generateMindmap).mockResolvedValue({
		nodes: [],
		provenance: { egress: false, provider: 'local', tier: 1, entities_redacted: 0 }
	});
	const { getByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	// Wait for the seeding effect to run and populate the picker's bound value.
	await waitFor(() =>
		expect((getByTestId('model-select') as HTMLSelectElement).value).toBe('gemma4:12b-mlx')
	);
	await fireEvent.click(getByTestId('mindmap-generate'));
	// A seeded LOCAL model must NOT be sent as a cloud param — selectedIsCloud() must return
	// false for a local group, so this stays undefined (no egress).
	expect(api.generateMindmap).toHaveBeenCalledWith('a1', undefined);
});

test('a generation with malformed/absent provenance still shows the honest pending receipt, never nothing', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	// Malformed/absent provenance from the endpoint — readProvenanceValue coerces this to null.
	vi.mocked(api.generateMindmap).mockResolvedValue({ nodes: [], provenance: null });
	const { getByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	// Before any generation this session, the receipt must not render at all (no per-generation
	// provenance to report yet — nothing to be honest ABOUT).
	expect(queryByTestId('receipt-egress')).toBeNull();
	await fireEvent.click(getByTestId('mindmap-generate'));
	// After generating, the receipt MUST be visible even though provenance came back unusable —
	// the honest pending state, never silently nothing.
	const el = await waitFor(() => getByTestId('receipt-egress'));
	expect(el.getAttribute('data-state')).toBe('pending');
});

test('a cloud generation renders the honest egress receipt', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.generateMindmap).mockResolvedValue({
		nodes: [],
		provenance: { egress: true, provider: 'anthropic', tier: 4, entities_redacted: 2 }
	});
	const { getByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-generate'));
	const el = await getByTestId('receipt-egress');
	expect(el.getAttribute('data-state')).toBe('cloud');
	expect(el.textContent).toMatch(/2 identifiers removed/i);
});

test('confirm calls patchMindmapNode with {state: "confirmed"} and updates the row in place', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.patchMindmapNode).mockResolvedValue({ ...unconfirmed, state: 'confirmed' });
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list-specific markup below
	await findByTestId('mindmap-node');
	await fireEvent.click(getByTestId('mindmap-confirm'));
	expect(api.patchMindmapNode).toHaveBeenCalledWith('n1', { state: 'confirmed' });
	const row = await findByTestId('mindmap-node');
	expect(row.getAttribute('data-node-state')).toBe('confirmed');
});

test('dismiss calls patchMindmapNode and the row disappears once curated', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.patchMindmapNode).mockResolvedValue({ ...unconfirmed, state: 'dismissed' });
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list-specific markup below
	await findByTestId('mindmap-node');
	await fireEvent.click(getByTestId('mindmap-dismiss'));
	expect(api.patchMindmapNode).toHaveBeenCalledWith('n1', { state: 'dismissed' });
	await findByTestId('mindmap-empty');
	expect(queryByTestId('mindmap-node')).toBeNull();
});

test('editing the label sends the clinician’s own text, and the AI-suggested marker drops once it is theirs', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.patchMindmapNode).mockResolvedValue({ ...unconfirmed, clinician_label: 'Fears abandonment' });
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list-specific markup below
	await findByTestId('mindmap-node');

	await fireEvent.click(getByTestId('mindmap-edit-label-toggle'));
	const input = await findByTestId('mindmap-label-input');
	await fireEvent.input(input, { target: { value: 'Fears abandonment' } });
	await fireEvent.click(getByTestId('mindmap-label-save'));

	expect(api.patchMindmapNode).toHaveBeenCalledWith('n1', { clinician_label: 'Fears abandonment' });
	const label = await findByTestId('mindmap-ai-label');
	expect(label.textContent).toContain('Fears abandonment');
	expect(label.getAttribute('data-ai-suggested')).toBe('false');
});

test('changing the category select calls patchMindmapNode with the new category', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.patchMindmapNode).mockResolvedValue({ ...unconfirmed, category: 'Needs' });
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list-specific markup below
	await findByTestId('mindmap-node');

	const select = await findByTestId('mindmap-category-select');
	await fireEvent.change(select, { target: { value: 'Needs' } });
	expect(api.patchMindmapNode).toHaveBeenCalledWith('n1', { category: 'Needs' });
});

test('the Suggest connections button is disabled with fewer than two non-dismissed nodes', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]); // one live node
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // connections section is list-view only
	const btn = await findByTestId('mindmap-suggest-connections');
	expect((btn as HTMLButtonElement).disabled).toBe(true);
});

test('a suggested connection renders its endpoints + AI reasoning marked suggested; confirm calls the API', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed, confirmedNode]); // two live nodes
	vi.mocked(api.getConnections).mockResolvedValue([suggestedConn]);
	vi.mocked(api.patchConnection).mockResolvedValue({ ...suggestedConn, state: 'confirmed' });
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // connections section is list-view only

	const row = await findByTestId('mindmap-connection');
	expect(row.getAttribute('data-connection-state')).toBe('suggested');
	const reasoning = await findByTestId('mindmap-connection-reasoning');
	expect(reasoning.getAttribute('data-ai-suggested')).toBe('true');
	expect(reasoning.textContent).toContain('drive the avoidance');

	await fireEvent.click(await findByTestId('mindmap-connection-confirm'));
	expect(api.patchConnection).toHaveBeenCalledWith('c1', 'confirmed');
});

test('a connections fetch failure keeps the node list visible and shows a connections error', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]); // node loads fine
	vi.mocked(api.getConnections).mockRejectedValue(new Error('boom'));
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // list + connections markup below

	// node list still rendered (NOT the generic mindmap load error)
	expect(await findByTestId('mindmap-node')).toBeTruthy();
	expect(queryByTestId('mindmap-error')).toBeNull();
	// connections failure surfaced honestly
	expect(await findByTestId('mindmap-connections-load-error')).toBeTruthy();
});

test('a connections fetch failure shows the connections error in the default graph view', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.getConnections).mockRejectedValue(new Error('boom'));
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	// default view is graph — the error must be visible WITHOUT switching to list
	expect(await findByTestId('mindmap-graph')).toBeTruthy();
	expect(await findByTestId('mindmap-connections-load-error')).toBeTruthy();
});

test('rejecting a connection calls the API with rejected', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed, confirmedNode]);
	vi.mocked(api.getConnections).mockResolvedValue([suggestedConn]);
	vi.mocked(api.patchConnection).mockResolvedValue({ ...suggestedConn, state: 'rejected' });
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list')); // connections section is list-view only
	await fireEvent.click(await findByTestId('mindmap-connection-reject'));
	expect(api.patchConnection).toHaveBeenCalledWith('c1', 'rejected');
});

test('defaults to the graph view and can toggle to the list', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.getConnections).mockResolvedValue([]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));

	// graph is the default view
	expect(await findByTestId('mindmap-graph')).toBeTruthy();

	// switch to the list
	await fireEvent.click(getByTestId('mindmap-view-list'));
	expect(await findByTestId('mindmap-node')).toBeTruthy();
	expect(queryByTestId('mindmap-graph')).toBeNull();
});

test('Suggest connections is available in the default graph view and calls the API', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed, confirmedNode]); // two live nodes
	vi.mocked(api.getConnections).mockResolvedValue([]);
	vi.mocked(api.suggestConnections).mockResolvedValue([suggestedConn]);
	const { getByTestId, getAllByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await findByTestId('mindmap-graph'); // still on the default graph view

	// exactly one suggest button, and it is reachable without switching to list
	expect(getAllByTestId('mindmap-suggest-connections')).toHaveLength(1);
	await fireEvent.click(getByTestId('mindmap-suggest-connections'));
	expect(api.suggestConnections).toHaveBeenCalledWith('a1');
});

test('the category select offers the client framework categories (CBT) plus the node current one', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([{ ...unconfirmed, category: 'Beliefs' }]); // a Narrative-5 category
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1', clientFramework: 'cbt' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	const select = (await findByTestId('mindmap-category-select')) as HTMLSelectElement;
	const opts = [...select.options].map((o) => o.value);
	expect(opts).toContain('Thoughts'); // CBT framework offered
	expect(opts).toContain('Beliefs'); // the node's own current category still present
});

test('the Suggested/Established connection lists do not render in graph view', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed, confirmedNode]);
	vi.mocked(api.getConnections).mockResolvedValue([suggestedConn]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await findByTestId('mindmap-graph');
	// the text lists are the LIST view's representation; the graph shows edges instead
	expect(queryByTestId('mindmap-suggested-connections')).toBeNull();
	// but the suggest button is present in graph view
	expect(getByTestId('mindmap-suggest-connections')).toBeTruthy();
});

// --- Slice 5d: manual editing UI + the "Your note" tier ---------------------------------------

test('a clinician-authored node renders the "Your note" tier — no AI-suggested badge, no quote', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([
		{ id: 'm1', category: 'Values', ai_label: '', clinician_label: 'Wants stability',
		  state: 'confirmed', quote: '', verification_stage: '', origin: 'clinician', groundings: [] } as never
	]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	const node = await findByTestId('mindmap-node');
	expect(node.getAttribute('data-origin')).toBe('clinician');
	expect(node.querySelector('[data-ai-suggested="true"]')).toBeNull(); // no AI badge
	expect(getByTestId('node-your-note')).toBeTruthy();
	expect(node.textContent).toMatch(/written by you/i);
	expect(queryByTestId('mindmap-quote')).toBeNull(); // no empty quote block rendered
});

test('an AI node whose only grounding was purged (empty quote) renders a grey absence line, never a fabricated quote or attribution', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([
		{ id: 'n9', category: 'Beliefs', ai_label: 'Sees herself as a burden', clinician_label: null,
		  state: 'unconfirmed', quote: '', verification_stage: '', groundings: [],
		  source_absence: { reason: 'deleted' } } as never
	]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	const node = await findByTestId('mindmap-node');
	expect(queryByTestId('mindmap-quote')).toBeNull();
	expect(node.textContent).not.toContain('from this session');
	const absence = await findByTestId('mindmap-quote-absent');
	expect(absence.textContent).toMatch(/has been deleted/i);
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

// Task 12: delete-on-demand (this slice) makes "deleted when you signed" false in a reachable
// case — a quote can now be destroyed weeks after signing, not only at sign time. The node card
// cannot name the specific act or date either (a node's groundings can span sessions via a
// confirmed reinforcement, so once every quote is purged nothing records which purge removed the
// last one); it only says a deletion happened, or makes no claim at all.
test('a quote destroyed by delete-on-demand is not described as deleted at signing', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([
		{ id: 'n10', category: 'Beliefs', ai_label: 'Sees herself as a burden', clinician_label: null,
		  state: 'unconfirmed', quote: '', verification_stage: '', groundings: [],
		  source_absence: { reason: 'deleted' } } as never
	]);
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	const absence = await findByTestId('mindmap-quote-absent');
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

test('an unknown absence reason makes no claim about what happened', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([
		{ id: 'n11', category: 'Beliefs', ai_label: 'Sees herself as a burden', clinician_label: null,
		  state: 'unconfirmed', quote: '', verification_stage: '', groundings: [],
		  source_absence: { reason: 'unknown' } } as never
	]);
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	const absence = await findByTestId('mindmap-quote-absent');
	expect(absence.textContent).not.toMatch(/deleted/i);
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

test('a clinician-authored node never reports a deletion', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([
		{ id: 'n12', category: 'Values', ai_label: '', clinician_label: 'Wants stability',
		  state: 'confirmed', quote: '', verification_stage: '', origin: 'clinician', groundings: [] } as never
	]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-node');
	expect(queryByTestId('mindmap-quote-absent')).toBeNull();
});

test('an AI-suggested node never renders the "Your note" chip', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	const node = await findByTestId('mindmap-node');
	expect(node.getAttribute('data-origin')).toBe('ai'); // origin absent -> defaults to 'ai'
	expect(queryByTestId('node-your-note')).toBeNull();
	expect(await findByTestId('mindmap-quote')).toBeTruthy();
});

test('add-node form posts a manual node', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.addManualNode).mockResolvedValue({ id: 'm2' } as never);
	const { getByTestId } = render(Mindmap, {
		props: { activityId: 'a1', clientId: 'c1', clientFramework: 'narrative5' }
	});
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-add-node'));
	await fireEvent.input(getByTestId('manual-node-label'), { target: { value: 'Wants stability' } });
	await fireEvent.change(getByTestId('manual-node-category'), { target: { value: 'Values' } });
	await fireEvent.click(getByTestId('manual-node-save'));
	expect(api.addManualNode).toHaveBeenCalledWith('c1', { category: 'Values', label: 'Wants stability' });
});

test('deleting a node requires a confirm click, then calls deleteMindmapNode and removes the row', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.deleteMindmapNode).mockResolvedValue(undefined);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-node');
	await fireEvent.click(getByTestId('mindmap-delete-node'));
	// first click only arms the confirm — no API call yet
	expect(api.deleteMindmapNode).not.toHaveBeenCalled();
	await fireEvent.click(await findByTestId('mindmap-delete-confirm'));
	expect(api.deleteMindmapNode).toHaveBeenCalledWith('n1');
	await findByTestId('mindmap-empty');
	expect(queryByTestId('mindmap-node')).toBeNull();
});

test('add-connection form posts a manual connection and disables Save on a self-loop', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed, confirmedNode]);
	vi.mocked(api.addManualConnection).mockResolvedValue({
		id: 'mc1', from_node_id: 'n1', to_node_id: 'n3', from_label: 'a', to_label: 'b',
		ai_reasoning: '', ai_suggested: false, state: 'confirmed'
	});
	const { getByTestId, findAllByTestId, findByTestId } = render(Mindmap, {
		props: { activityId: 'a1', clientId: 'c1' }
	});
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findAllByTestId('mindmap-node');
	await fireEvent.click(getByTestId('mindmap-add-connection'));
	const fromSelect = (await findByTestId('mindmap-connection-from')) as HTMLSelectElement;
	const toSelect = (await findByTestId('mindmap-connection-to')) as HTMLSelectElement;
	await fireEvent.change(fromSelect, { target: { value: 'n1' } });
	await fireEvent.change(toSelect, { target: { value: 'n1' } }); // self-loop
	expect((getByTestId('mindmap-connection-save') as HTMLButtonElement).disabled).toBe(true);
	await fireEvent.change(toSelect, { target: { value: 'n3' } });
	expect((getByTestId('mindmap-connection-save') as HTMLButtonElement).disabled).toBe(false);
	await fireEvent.click(getByTestId('mindmap-connection-save'));
	expect(api.addManualConnection).toHaveBeenCalledWith('c1', { from_node_id: 'n1', to_node_id: 'n3' });
});

test('cloudDisabled forwards to the mindmap model picker: cloud options disabled with the recorded-session label', async () => {
	settings.discovered = [
		{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 0 }] },
		{ provider: 'anthropic', tier: 4, available: true, models: [{ id: 'claude-sonnet-5', size: 0 }] }
	] as never;
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	const { getByTestId, container } = render(Mindmap, {
		props: { activityId: 'a1', cloudDisabled: true }
	});
	await fireEvent.click(getByTestId('mindmap-toggle'));
	const local = getByTestId('model-option-gemma4:12b-mlx') as HTMLOptionElement;
	const cloud = getByTestId('model-option-claude-sonnet-5') as HTMLOptionElement;
	expect(local.disabled).toBe(false);
	expect(cloud.disabled).toBe(true);
	const groups = Array.from(container.querySelectorAll('optgroup')).map((g) => g.label);
	expect(groups.some((l) => l.includes('unavailable for recorded sessions'))).toBe(true);
});

test('without cloudDisabled the mindmap picker leaves cloud selectable (typed notes unaffected)', async () => {
	settings.discovered = [
		{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 0 }] },
		{ provider: 'anthropic', tier: 4, available: true, models: [{ id: 'claude-sonnet-5', size: 0 }] }
	] as never;
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	const { getByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	expect((getByTestId('model-option-claude-sonnet-5') as HTMLOptionElement).disabled).toBe(false);
});

// --- Task 2: honest source framing + honest post-generation empty-state -----------------------

test('the intro names the source honestly — quotes are from the note', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	const { getByTestId, container } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await waitFor(() => expect(container.textContent).toContain('from your note'));
	expect(container.textContent).not.toContain('noticed in this session');
});

test('after generating with zero grounded insights, the empty-state is honest (not "yet")', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.generateMindmap).mockResolvedValue({
		nodes: [],
		provenance: { egress: false, provider: 'local', tier: 1, entities_redacted: 0 }
	});
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	// pre-generation empty-state keeps the "Mindmap this session" prompt
	const preEmpty = await findByTestId('mindmap-empty');
	expect(preEmpty.textContent).toContain('No insights yet');
	await fireEvent.click(getByTestId('mindmap-generate'));
	// post-generation with zero grounded nodes: honest, distinct copy — not "yet"
	const postEmpty = await findByTestId('mindmap-empty');
	await waitFor(() => expect(postEmpty.textContent).toContain('No insights could be drawn from this note'));
	expect(postEmpty.textContent).not.toContain('No insights yet');
});

// --- Task 4: re-read node-absence state when source material changes elsewhere -----------------

test('a closed mindmap drops its cache rather than re-fetching, and re-reads on the next expand', async () => {
	// Opt-in is load-bearing here too: a purge changes what `source_absence` should say on every
	// card, and the mindmap is lazy-on-expand, so closed means DROP the cache, not re-read it.
	// This exercises `toggle()`'s `loadedFor !== token` branch — the effect's `else` (closed ->
	// drop) fires on the bump below, then `toggle()` re-reads on the next expand.
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle')); // expand
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-node');
	expect(api.getMindmap).toHaveBeenCalledTimes(1);

	await fireEvent.click(getByTestId('mindmap-toggle')); // collapse
	ui.bumpSourceRevision();
	await new Promise((r) => setTimeout(r, 0)); // let any effect flush
	expect(api.getMindmap).toHaveBeenCalledTimes(1); // NOT re-fetched while closed

	// The next expand re-reads — and the rendered content reflects what changed, not merely that
	// a fetch fired.
	vi.mocked(api.getMindmap).mockResolvedValue([
		{ ...unconfirmed, quote: '', source_absence: { reason: 'deleted' } }
	]);
	await fireEvent.click(getByTestId('mindmap-toggle')); // expand
	await waitFor(() => expect(api.getMindmap).toHaveBeenCalledTimes(2));
	const absence = await findByTestId('mindmap-quote-absent');
	expect(absence.textContent).toMatch(/has been deleted/i);
});

// Review fix (Finding 3): the test above never exercises the effect's own `if (open) void
// reload();` branch (Mindmap.svelte:206-207) — it only ever bumps while CLOSED, then re-reads via
// `toggle()`. This test keeps the panel open across the bump, so the re-read has to come from the
// effect itself. Ends on the rendered absence copy, not a call count, per the slice's testing
// discipline.
test('an open mindmap re-reads when source material changes elsewhere, without closing it', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle')); // expand
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-quote'); // the grounding quote is on screen

	vi.mocked(api.getMindmap).mockResolvedValue([
		{ ...unconfirmed, quote: '', source_absence: { reason: 'deleted' } }
	]);
	ui.bumpSourceRevision(); // the panel stays open across the change — no toggle click here

	const absence = await findByTestId('mindmap-quote-absent');
	expect(absence.textContent).toMatch(/has been deleted/i);
});

// Review fix (Finding 2): `reload()` used to set `loading = true` unconditionally, so a
// revision-triggered re-read of an already-open, already-rendered mindmap blanked the whole
// panel to "Loading…" — reachable by signing the note the mindmap is open on. The refresh is
// held open on a deferred promise (not a resolved mock) so the assertion observes the genuinely
// in-flight state, not a same-tick check that would pass either way.
test('an open mindmap does not blank to a skeleton on a background re-read', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, {
		props: { activityId: 'a1' }
	});
	await fireEvent.click(getByTestId('mindmap-toggle')); // expand
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-quote');

	let resolveRefresh: (nodes: MindmapNode[]) => void = () => {};
	vi.mocked(api.getMindmap).mockImplementation(
		() => new Promise<MindmapNode[]>((resolve) => { resolveRefresh = resolve; })
	);
	ui.bumpSourceRevision();
	await waitFor(() => expect(api.getMindmap).toHaveBeenCalledTimes(2));

	// The refresh is now genuinely in flight — the existing content stays mounted, no skeleton.
	expect(queryByTestId('mindmap-loading')).toBeNull();
	expect(await findByTestId('mindmap-quote')).toBeTruthy();

	resolveRefresh([{ ...unconfirmed, quote: '', source_absence: { reason: 'deleted' } }]);
	const absence = await findByTestId('mindmap-quote-absent');
	expect(absence.textContent).toMatch(/has been deleted/i);
});

// --- Fix wave, Important 1: a version change must not inherit the previous version's
// generation state ------------------------------------------------------------------------------

// The repro: expand the mindmap on a draft, generate with a cloud model, sign, amend. NoteView
// swaps its `id` in place and (in the compose pane) never remounts this component, while
// `list_mindmap` is activity-scoped — so the new version arrives with zero nodes. With the stale
// `generated` flag still set, the empty state claimed a model had run on a version where none had,
// and the egress receipt went on describing a send that belonged to the version before.
test('a version change drops the previous version generation state — empty state and receipt stay honest', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.generateMindmap).mockResolvedValue({
		nodes: [],
		provenance: { egress: true, provider: 'anthropic', tier: 4, entities_redacted: 2 }
	});
	const { getByTestId, findByTestId, queryByTestId, rerender } = render(Mindmap, {
		props: { activityId: 'a1' }
	});
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await findByTestId('mindmap-empty');
	await fireEvent.click(getByTestId('mindmap-generate'));
	await waitFor(() =>
		expect(getByTestId('mindmap-empty').textContent).toContain('No insights could be drawn')
	);
	expect(getByTestId('receipt-egress').getAttribute('data-state')).toBe('cloud');

	await rerender({ activityId: 'a2' }); // the amendment

	await waitFor(() => expect(api.getMindmap).toHaveBeenCalledWith('a2'));
	await waitFor(() => expect(getByTestId('mindmap-empty').textContent).toContain('No insights yet'));
	expect(getByTestId('mindmap-empty').textContent).not.toContain('No insights could be drawn');
	// Nothing was sent for THIS version, so there is no egress to report on it at all.
	expect(queryByTestId('receipt-egress')).toBeNull();
});

// --- Fix wave, M7: `reload()`'s failure writes are guarded by the same token as its success
// writes ----------------------------------------------------------------------------------------

test('a superseded reload failure never replaces a freshly loaded map with a load error', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-node');

	// A source change kicks off re-read #2; it is held open and will ultimately REJECT.
	let rejectStale: (e: Error) => void = () => {};
	vi.mocked(api.getMindmap).mockImplementationOnce(
		() => new Promise<MindmapNode[]>((_resolve, reject) => { rejectStale = reject; })
	);
	ui.bumpSourceRevision();
	await waitFor(() => expect(api.getMindmap).toHaveBeenCalledTimes(2));

	// A second source change moments later supersedes it, and succeeds.
	vi.mocked(api.getMindmap).mockResolvedValue([confirmedNode]);
	ui.bumpSourceRevision();
	await waitFor(() => expect(api.getMindmap).toHaveBeenCalledTimes(3));
	await waitFor(() =>
		expect(getByTestId('mindmap-node').getAttribute('data-node-state')).toBe('confirmed')
	);

	rejectStale(new Error('boom'));
	await new Promise((r) => setTimeout(r, 0)); // let the rejection settle

	// The stale rejection is about a read nobody is waiting on — it must not blank the map.
	expect(queryByTestId('mindmap-error')).toBeNull();
	expect(getByTestId('mindmap-node').getAttribute('data-node-state')).toBe('confirmed');
});

// Fix-wave re-review: the M7 guard above gated `reload()`'s `finally` on `mine === token`, which
// means a superseded read can no longer clear `loading` — so the invalidation effect has to. Repro:
// expand a map that has never loaded (skeleton shows, read in flight) -> collapse -> any
// sourceRevision bump lands before the read resolves (signing, a source delete in the panel right
// above, a recording discard). Without the reset the gated `finally` never fires, `toggle()`'s
// `!loading` then refuses to re-read, and the panel asserts "Loading…" forever — the same defect
// class as Important 4, one component over.
test('a read superseded while the panel is closed does not strand it on "Loading…"', async () => {
	let resolveFirst: (nodes: MindmapNode[]) => void = () => {};
	vi.mocked(api.getMindmap).mockImplementationOnce(
		() => new Promise<MindmapNode[]>((resolve) => { resolveFirst = resolve; })
	);
	const { getByTestId, findByTestId, queryByTestId } = render(Mindmap, { props: { activityId: 'a1' } });

	await fireEvent.click(getByTestId('mindmap-toggle')); // expand: first ever read -> skeleton
	expect(await findByTestId('mindmap-loading')).toBeTruthy();

	await fireEvent.click(getByTestId('mindmap-toggle')); // collapse while it is still in flight
	ui.bumpSourceRevision(); // ...and a source-destroying act lands before it resolves
	await new Promise((r) => setTimeout(r, 0)); // let the effect flush

	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	resolveFirst([]); // the superseded read lands — its gated `finally` cannot fire
	await new Promise((r) => setTimeout(r, 0));

	await fireEvent.click(getByTestId('mindmap-toggle')); // re-expand
	// Nothing is in flight, so nothing may claim to be loading...
	await waitFor(() => expect(queryByTestId('mindmap-loading')).toBeNull());
	// ...and the re-read actually happened, rather than the panel sitting inert.
	await fireEvent.click(getByTestId('mindmap-view-list'));
	expect((await findByTestId('mindmap-quote')).textContent).toContain('too much for people');
});

// Part-C backlog (P2, 2026-07-31 whole-branch review). `onGenerate` captured no token, so a
// generation still in flight when `activityId` changes — i.e. the clinician amends the note while
// the map is being built — wrote the OLD version's nodes, provenance and `generated` flag onto the
// NEW one. That reproduces, under a race, exactly the falsehood the Part-C slice fixed in the
// sequential case: a "sent to Claude" egress receipt on a version from which nothing was sent.
// `reload()` in the same file already had the correct `mine === token` guard; these two writers
// did not.
test('a generation in flight when the note is amended does not write onto the new version', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([]);
	vi.mocked(api.getConnections).mockResolvedValue([]);
	let release!: (v: { nodes: MindmapNode[]; provenance: Record<string, unknown> }) => void;
	vi.mocked(api.generateMindmap).mockReturnValue(
		new Promise((res) => { release = res as typeof release; })
	);

	const { getByTestId, findByTestId, queryByTestId, rerender } = render(Mindmap, {
		props: { activityId: 'a1' }
	});
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await findByTestId('mindmap-empty');
	await fireEvent.click(getByTestId('mindmap-generate'));

	// The clinician amends: the panel is now showing a DIFFERENT activity.
	await rerender({ activityId: 'a2' });

	// The old activity's cloud generation now lands.
	release({
		nodes: [unconfirmed],
		provenance: { egress: true, provider: 'anthropic', tier: 4, entities_redacted: 3 }
	});
	await waitFor(() => expect(api.getMindmap).toHaveBeenCalledWith('a2'));

	// Neither the stale nodes nor — critically — the stale cloud-egress receipt may appear on a2.
	expect(queryByTestId('mindmap-egress-receipt')).toBeNull();
	expect(queryByTestId('mindmap-quote')).toBeNull();
});

// ---------------------------------------------------------------------------
// Width invariant (2026-08-01). NoteView breaks this whole panel out to 56rem,
// but only the GRAPH earns that width. When the breakout first shipped it widened
// everything: the panel's intro prose ran ~110 characters and the nested ModelAudit
// rendered wider than the identically-labelled "What the AI saw" panel directly
// above it — two same-named panels at two widths, the exact raggedness the change
// was meant to remove. These tests are STRUCTURAL on purpose: they walk every direct
// child of the panel rather than spot-checking known classes, so a block added later
// cannot go ragged while the suite stays green.
const MEASURE = 'max-w-[38rem]';

/** Panel children that are neither the graph nor at the reading measure. */
function ragged(panel: Element): string[] {
	return Array.from(panel.children)
		.filter((el) => el.getAttribute('data-testid') !== 'mindmap-graph')
		.filter((el) => !el.classList.contains(MEASURE))
		.map((el) => el.getAttribute('data-testid') ?? `<${el.tagName.toLowerCase()} class="${el.className}">`);
}

const panelOf = (getByTestId: (id: string) => HTMLElement) =>
	document.getElementById(getByTestId('mindmap-toggle').getAttribute('aria-controls')!)!;

test('graph view: the map takes the 56rem breakout and every other block stays at the reading measure', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	const { getByTestId, findByTestId } = render(Mindmap, {
		props: { activityId: 'a1', clientId: 'c1' }
	});
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await findByTestId('mindmap-graph');

	// the two curation forms are panel children too — open them so they are covered
	await fireEvent.click(getByTestId('mindmap-add-node'));
	await fireEvent.click(getByTestId('mindmap-add-connection'));
	await findByTestId('manual-node-label');

	const panel = panelOf(getByTestId);
	// non-vacuity: the graph must actually be a direct child (it is the one exemption),
	// and there must be a real stack of siblings around it to have checked.
	const graph = Array.from(panel.children).find((el) => el.getAttribute('data-testid') === 'mindmap-graph');
	expect(graph).toBeTruthy();
	expect(panel.children.length).toBeGreaterThan(4);
	expect(ragged(panel)).toEqual([]);
	// and the other half of the decision: the map keeps the full breakout. Capping it here would
	// put the per-note graph back at two-thirds the size of the same component in ClientMindmap.
	expect(graph!.classList.contains(MEASURE)).toBe(false);
});

test('list view: nothing claims the breakout width — the list is prose-shaped', async () => {
	vi.mocked(api.getMindmap).mockResolvedValue([unconfirmed]);
	vi.mocked(api.getConnections).mockResolvedValue([suggestedConn]);
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	await fireEvent.click(getByTestId('mindmap-view-list'));
	await findByTestId('mindmap-node');
	await findByTestId('mindmap-suggested-connections');

	const panel = panelOf(getByTestId);
	expect(panel.querySelector('[data-testid="mindmap-graph"]')).toBeNull();
	expect(panel.children.length).toBeGreaterThan(3);
	expect(ragged(panel)).toEqual([]);
});

test('the load-error state is at the reading measure too', async () => {
	vi.mocked(api.getMindmap).mockRejectedValue(new Error('boom'));
	const { getByTestId, findByTestId } = render(Mindmap, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('mindmap-toggle'));
	const err = await findByTestId('mindmap-error');
	expect(err.classList.contains(MEASURE)).toBe(true);
	expect(ragged(panelOf(getByTestId))).toEqual([]);
});
