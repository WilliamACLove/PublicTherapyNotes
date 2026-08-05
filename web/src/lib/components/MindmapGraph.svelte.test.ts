// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, vi } from 'vitest';
import MindmapGraph from './MindmapGraph.svelte';
import type { MindmapNode, MindmapConnection } from '$lib/api/mindmap';

const nodes: MindmapNode[] = [
	{ id: 'n1', category: 'Beliefs', ai_label: 'Must be perfect', clinician_label: null,
	  state: 'unconfirmed', quote: 'I must be perfect', verification_stage: 'exact', pos_x: null, pos_y: null },
	{ id: 'n2', category: 'Needs', ai_label: 'Wants approval', clinician_label: null,
	  state: 'confirmed', quote: 'I need them to like me', verification_stage: 'exact', pos_x: 0.2, pos_y: 0.3 },
	{ id: 'n3', category: 'Strategies', ai_label: 'Avoids risk', clinician_label: null,
	  state: 'dismissed', quote: 'I do not try new things', verification_stage: 'exact', pos_x: null, pos_y: null }
];
const connections: MindmapConnection[] = [
	{ id: 'c1', from_node_id: 'n1', to_node_id: 'n2', from_label: 'Must be perfect', to_label: 'Wants approval',
	  ai_reasoning: 'perfectionism drives the need', ai_suggested: true, state: 'suggested' }
];

function props(over = {}) {
	return {
		nodes, connections,
		onPatchNode: vi.fn(), onPatchConnection: vi.fn(), onSavePosition: vi.fn(), onResetLayout: vi.fn(),
		onDeleteNode: vi.fn(),
		...over
	};
}

test('renders one node per NON-dismissed node and one edge per connection, with honesty data-*', () => {
	const { getAllByTestId, queryAllByTestId } = render(MindmapGraph, { props: props() });
	const nodeEls = getAllByTestId('graph-node');
	expect(nodeEls.length).toBe(2); // n3 dismissed -> not rendered
	const states = nodeEls.map((e) => e.getAttribute('data-node-state')).sort();
	expect(states).toEqual(['confirmed', 'unconfirmed']);
	// n1 (AI-origin, unconfirmed) is marked AI-suggested; n2 (confirmed) is not — endorsement retires it
	expect(nodeEls.some((e) => e.getAttribute('data-ai-suggested') === 'true')).toBe(true);
	const edges = queryAllByTestId('graph-edge');
	expect(edges.length).toBe(1);
	expect(edges[0].getAttribute('data-connection-state')).toBe('suggested');
});

test('clicking a node shows the verbatim quote BEFORE the AI label (truth hierarchy)', async () => {
	const { getAllByTestId, findByTestId } = render(MindmapGraph, { props: props() });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const quote = await findByTestId('graph-detail-quote');
	const aiLabel = await findByTestId('graph-detail-ai-label');
	expect(quote.textContent).toContain('perfect');
	// DOM order: the quote (fact) appears before the AI framing
	expect(quote.compareDocumentPosition(aiLabel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test('confirming a node from its detail calls onPatchNode', async () => {
	const p = props();
	const { getAllByTestId, findByTestId } = render(MindmapGraph, { props: p });
	// n1 is unconfirmed -> its detail has a Confirm control
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	await fireEvent.click(await findByTestId('graph-node-confirm'));
	expect(p.onPatchNode).toHaveBeenCalledWith('n1', { state: 'confirmed' });
});

test('clicking a suggested edge shows reasoning + confirm/reject wired to onPatchConnection', async () => {
	const p = props();
	const { getByTestId, findByTestId } = render(MindmapGraph, { props: p });
	await fireEvent.click(getByTestId('graph-edge'));
	const detail = await findByTestId('graph-detail');
	expect(detail.textContent).toContain('perfectionism drives the need');
	await fireEvent.click(await findByTestId('graph-conn-reject'));
	expect(p.onPatchConnection).toHaveBeenCalledWith('c1', 'rejected');
});

test('dragging a node saves its normalized position once on drop', async () => {
	const p = props();
	const { getByTestId, getAllByTestId } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	svg.getBoundingClientRect = () =>
		({ left: 0, top: 0, width: 1000, height: 700, right: 1000, bottom: 700, x: 0, y: 0, toJSON() {} }) as DOMRect;
	const node = getAllByTestId('graph-node')[0];
	await fireEvent.pointerDown(node, { clientX: 100, clientY: 100 });
	await fireEvent.pointerMove(svg, { clientX: 500, clientY: 350 });
	await fireEvent.pointerUp(svg, { clientX: 500, clientY: 350 });
	expect(p.onSavePosition).toHaveBeenCalledTimes(1);
	const [id, x, y] = p.onSavePosition.mock.calls[0];
	expect(id).toBe('n1');
	expect(x).toBeGreaterThanOrEqual(0);
	expect(x).toBeLessThanOrEqual(1);
	expect(y).toBeGreaterThanOrEqual(0);
	expect(y).toBeLessThanOrEqual(1);
});

test('keyboard Enter selects a node even after a prior drag (moved flag reset)', async () => {
	const p = props();
	const { getByTestId, getAllByTestId, findByTestId } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	svg.getBoundingClientRect = () =>
		({ left: 0, top: 0, width: 1000, height: 700, right: 1000, bottom: 700, x: 0, y: 0, toJSON() {} }) as DOMRect;
	const nodes = getAllByTestId('graph-node');
	// drag node 0 (leaves moved=true under the old code)
	await fireEvent.pointerDown(nodes[0], { clientX: 100, clientY: 100 });
	await fireEvent.pointerMove(svg, { clientX: 700, clientY: 500 });
	await fireEvent.pointerUp(svg, { clientX: 700, clientY: 500 });
	// keyboard-select a node -> detail must appear
	await fireEvent.keyDown(nodes[1], { key: 'Enter' });
	expect(await findByTestId('graph-detail')).toBeTruthy();
});

test('Reset arrangement calls onResetLayout', async () => {
	const p = props();
	const { getByTestId } = render(MindmapGraph, { props: p });
	await fireEvent.click(getByTestId('graph-reset'));
	expect(p.onResetLayout).toHaveBeenCalled();
});

test('a CONFIRMED node reads data-ai-suggested=false — endorsement, not naming, retires the marker', () => {
	const named: MindmapNode = {
		id: 'n9', category: 'Values', ai_label: 'AI framing', clinician_label: 'My own words',
		state: 'confirmed', quote: 'honesty matters', verification_stage: 'exact', pos_x: null, pos_y: null
	};
	const { getAllByTestId } = render(MindmapGraph, { props: props({ nodes: [named] }) });
	const el = getAllByTestId('graph-node')[0];
	expect(el.getAttribute('data-ai-suggested')).toBe('false');
});

test('a node with no session date does not falsely claim "from this session"', async () => {
	const noDate: MindmapNode = {
		id: 'nd', category: 'Beliefs', ai_label: 'X', clinician_label: null,
		state: 'unconfirmed', quote: 'some quote', verification_stage: 'exact', pos_x: null, pos_y: null,
		session_date: null
	};
	const { getAllByTestId, findByTestId } = render(MindmapGraph, { props: props({ nodes: [noDate] }) });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const attr = await findByTestId('graph-detail-attribution');
	expect(attr.textContent).not.toContain('this session');
	expect(attr.textContent).toContain('not recorded');
});

test('Reset arrangement clears a dragged node override (node returns to its saved position)', async () => {
	const p = props();
	const { getByTestId, getAllByTestId } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	svg.getBoundingClientRect = () =>
		({ left: 0, top: 0, width: 1000, height: 700, right: 1000, bottom: 700, x: 0, y: 0, toJSON() {} }) as DOMRect;
	// n2 (pos_x:0.2, pos_y:0.3) saved transform with the -78/-30 card offset -> translate(122 180)
	const nodes = getAllByTestId('graph-node');
	const saved = nodes[1];
	await fireEvent.pointerDown(saved, { clientX: 100, clientY: 100 });
	await fireEvent.pointerMove(svg, { clientX: 800, clientY: 600 });
	await fireEvent.pointerUp(svg, { clientX: 800, clientY: 600 });
	// after drag, it is NOT at the saved transform
	expect(saved.getAttribute('transform')).not.toBe('translate(122 180)');
	await fireEvent.click(getByTestId('graph-reset'));
	// override cleared -> back to saved-position-derived transform
	expect(saved.getAttribute('transform')).toBe('translate(122 180)');
});

test('Edit label in the graph detail sends the clinician text and KEEPS the AI marker', async () => {
	const p = props();
	// simulate the parent updating the node after the patch: re-render with clinician_label set
	const { getAllByTestId, findByTestId, rerender } = render(MindmapGraph, { props: p });
	await fireEvent.click(getAllByTestId('graph-node')[0]); // n1, unconfirmed, clinician_label null
	await fireEvent.click(await findByTestId('graph-edit-label-toggle'));
	const input = (await findByTestId('graph-label-input')) as HTMLInputElement;
	expect(input.value).toBe('Must be perfect'); // pre-filled with the displayed label
	await fireEvent.input(input, { target: { value: 'Fears failure' } });
	await fireEvent.click(await findByTestId('graph-label-save'));
	expect(p.onPatchNode).toHaveBeenCalledWith('n1', { clinician_label: 'Fears failure' });

	// The node now carries her wording — but it is STILL the model's proposal, and she has not
	// endorsed it (`state` is untouched). The marker must survive, because rewording changes who
	// wrote the label, not whose claim it is. Until 2026-08-01 the badge cleared here, which let
	// an editorial act read as an endorsement — and diverged from the export, which has always
	// keyed the tier on origin/state (`$lib/mindmap/export.ts::nodeTier`).
	const named = { ...nodes[0], clinician_label: 'Fears failure' };
	await rerender({ ...p, nodes: [named, nodes[1], nodes[2]] });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const aiLabel = await findByTestId('graph-detail-ai-label');
	expect(aiLabel.getAttribute('data-ai-suggested')).toBe('true');
	// Scoped to the detail panel's own label element — the legend ALSO says "AI-suggested"
	// (truthfully, as a general explanation), so a page-wide query would be a false positive.
	expect(aiLabel.textContent).toContain('AI-suggested');
});

test('confirming an AI node clears the marker — endorsement is what retires it, not rewording', async () => {
	// The other half of the rule, so neither direction can regress silently: `state === confirmed`
	// is the ONLY thing that retires the badge on an AI-origin node. Matches export.ts::nodeTier,
	// which renders exactly this node as "confirmed" rather than "AI-suggested (unconfirmed)".
	const confirmed = { ...nodes[0], state: 'confirmed' as const };
	const { getAllByTestId, findByTestId } = render(MindmapGraph, {
		props: props({ nodes: [confirmed], connections: [] })
	});
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const aiLabel = await findByTestId('graph-detail-ai-label');
	expect(aiLabel.getAttribute('data-ai-suggested')).toBe('false');
	expect(aiLabel.textContent).not.toContain('AI-suggested');
});

test('Edit label with an empty value is a no-op (no API call)', async () => {
	const p = props();
	const { getAllByTestId, findByTestId } = render(MindmapGraph, { props: p });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	await fireEvent.click(await findByTestId('graph-edit-label-toggle'));
	const input = await findByTestId('graph-label-input');
	await fireEvent.input(input, { target: { value: '   ' } });
	await fireEvent.click(await findByTestId('graph-label-save'));
	expect(p.onPatchNode).not.toHaveBeenCalled();
});

test('Cancel closes the editor without calling the API', async () => {
	const p = props();
	const { getAllByTestId, findByTestId, queryByTestId } = render(MindmapGraph, { props: p });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	await fireEvent.click(await findByTestId('graph-edit-label-toggle'));
	await fireEvent.click(await findByTestId('graph-label-cancel'));
	expect(queryByTestId('graph-label-input')).toBeNull();
	expect(p.onPatchNode).not.toHaveBeenCalled();
});

test('a reinforced node shows a truthful "supported by N sessions" weight; a single-session node does not', async () => {
	const reinforced: MindmapNode = {
		id: 'r1', category: 'Beliefs', ai_label: 'Must be perfect', clinician_label: null,
		state: 'confirmed', quote: 'she must be perfect', verification_stage: 'exact',
		pos_x: null, pos_y: null, session_count: 2,
		groundings: [
			{ quote: 'she must be perfect', session_date: '2026-07-01', verification_stage: 'exact' },
			{ quote: 'i must be perfect always', session_date: '2026-07-08', verification_stage: 'exact' }
		]
	};
	const rendered = render(MindmapGraph, {
		props: props({ nodes: [reinforced], connections: [] })
	});
	const { getByTestId, getAllByTestId, findByTestId } = rendered;
	// weight chip on the card
	const weight = getByTestId('graph-node-weight');
	expect(weight.textContent).toMatch(/2 sessions/i);
	// detail lists each session's grounded quote
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const gr = await findByTestId('graph-detail-groundings');
	expect(gr.textContent).toContain('2026-07-01');
	expect(gr.textContent).toContain('2026-07-08');
	// unmount before rendering a second instance in this test (matches this suite's
	// established pattern, e.g. NoteView.svelte.test.ts's "signed/draft" test) — Svelte's
	// runtime otherwise throws `rune_outside_svelte` when a second component mounts before
	// the first is torn down within the same test.
	rendered.unmount();

	// a single-session node: no chip
	const single = { ...reinforced, id: 's1', session_count: 1, groundings: [reinforced.groundings![0]] };
	const one = render(MindmapGraph, { props: props({ nodes: [single], connections: [] }) });
	expect(one.queryByTestId('graph-node-weight')).toBeNull();
});

test('renders a "how to read this map" legend stating the quote is the only asserted fact', () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const legend = getByTestId('graph-legend');
	// honesty content, asserted on text (not color)
	expect(legend.textContent).toContain('verbatim quote');
	expect(legend.textContent).toMatch(/only asserted fact/i);
	// the connection encodings are explained
	expect(legend.textContent).toMatch(/confirmed/i);
	expect(legend.textContent).toMatch(/suggested/i);
	// node outline (dashed/solid) encodes CONFIRMATION ONLY — must NOT claim a dashed node's
	// label is "an AI label" (false once reword-without-confirm is reachable: a dashed node can
	// carry the clinician's own reworded text)
	expect(legend.textContent?.toLowerCase()).not.toContain('an ai label');
	expect(legend.textContent).toMatch(/not yet confirmed/i);
	// the AI-suggested marker (a SEPARATE axis, keyed on clinician_label==null) must be explained
	// as clearing once the clinician rewords the label
	expect(legend.textContent).toMatch(/AI-suggested/);
	expect(legend.textContent).toMatch(/reword|your own words/i);
});

const viewBoxOf = (el: Element) => (el.getAttribute('viewBox') ?? '').split(/\s+/).map(Number); // [x,y,w,h]
const rectMock = (svg: Element) => {
	(svg as SVGSVGElement).getBoundingClientRect = () =>
		({ left: 0, top: 0, width: 1000, height: 700, right: 1000, bottom: 700, x: 0, y: 0, toJSON() {} }) as DOMRect;
};

test('zoom in shrinks the viewBox, zoom out grows it, and both clamp', async () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	const w0 = viewBoxOf(svg)[2];
	await fireEvent.click(getByTestId('graph-zoom-in'));
	const w1 = viewBoxOf(svg)[2];
	expect(w1).toBeLessThan(w0);
	await fireEvent.click(getByTestId('graph-zoom-out'));
	expect(viewBoxOf(svg)[2]).toBeGreaterThan(w1);
	for (let i = 0; i < 25; i++) await fireEvent.click(getByTestId('graph-zoom-in'));
	expect(viewBoxOf(svg)[2]).toBeGreaterThanOrEqual(520 - 0.01); // MIN_VIEW_W clamp
	for (let i = 0; i < 25; i++) await fireEvent.click(getByTestId('graph-zoom-out'));
	expect(viewBoxOf(svg)[2]).toBeLessThanOrEqual(1000 + 0.01); // few nodes -> content width 1000
});

test('Fit sets a viewBox at the viewport aspect ratio, within bounds', async () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	await fireEvent.click(getByTestId('graph-zoom-fit'));
	const [, , w, h] = viewBoxOf(svg);
	expect(Math.abs(h / w - 700 / 1000)).toBeLessThan(0.01);
	expect(w).toBeGreaterThanOrEqual(520 - 0.01);
	expect(w).toBeLessThanOrEqual(1000 + 0.01);
});

test('a node dragged to screen-center under a panned+zoomed view saves the view-center norm', async () => {
	const p = props();
	const { getByTestId, getAllByTestId } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	rectMock(svg); // the 1000x700 getBoundingClientRect mock helper already in this file
	await fireEvent.click(getByTestId('graph-zoom-in')); // non-identity zoom
	// pan so view.x / view.y become non-zero
	const surface = getByTestId('graph-pan-surface');
	await fireEvent.pointerDown(surface, { clientX: 250, clientY: 250 });
	await fireEvent.pointerMove(svg, { clientX: 120, clientY: 120 });
	await fireEvent.pointerUp(svg, { clientX: 120, clientY: 120 });
	const [vx, vy, vw, vh] = (svg.getAttribute('viewBox') ?? '').split(/\s+/).map(Number);
	// drag a node to the element center (500,350 of the mocked 1000x700 rect)
	const node = getAllByTestId('graph-node')[0];
	await fireEvent.pointerDown(node, { clientX: 300, clientY: 300 });
	await fireEvent.pointerMove(svg, { clientX: 500, clientY: 350 });
	await fireEvent.pointerUp(svg, { clientX: 500, clientY: 350 });
	expect(p.onSavePosition).toHaveBeenCalled();
	const [, x, y] = p.onSavePosition.mock.calls.at(-1)!;
	// content for the 2-live-node fixture is 1000x700; element-center => the view center
	expect(x).toBeCloseTo((vx + vw / 2) / 1000, 4);
	expect(y).toBeCloseTo((vy + vh / 2) / 700, 4);
});

test('a node card auto-sizes its width to a long label; a short label stays at the 156 minimum', () => {
	const longNode: MindmapNode = {
		id: 'long', category: 'Narratives', ai_label: 'Self-reported high work stress and exhaustion',
		clinician_label: null, state: 'unconfirmed', quote: 'q', verification_stage: 'exact',
		pos_x: null, pos_y: null
	};
	const shortNode: MindmapNode = { ...longNode, id: 'short', ai_label: 'Anxiety' };
	const { getAllByTestId } = render(MindmapGraph, { props: props({ nodes: [longNode, shortNode], connections: [] }) });
	const gs = getAllByTestId('graph-node'); // input order preserved (neither dismissed)
	const rectWidth = (g: Element) => Number(g.querySelector('rect')!.getAttribute('width'));
	expect(rectWidth(gs[0])).toBeGreaterThan(156); // long label -> wider card
	expect(rectWidth(gs[1])).toBe(156);            // short label -> minimum
});

test('wheel over the canvas zooms (scroll up = zoom in)', async () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	rectMock(svg);
	const w0 = viewBoxOf(svg)[2];
	await fireEvent.wheel(svg, { deltaY: -300, clientX: 500, clientY: 350 });
	expect(viewBoxOf(svg)[2]).toBeLessThan(w0);
});

test('dragging the background pans the view and does NOT move a node', async () => {
	const p = props();
	const { getByTestId } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	rectMock(svg);
	const [x0, y0] = viewBoxOf(svg);
	const surface = getByTestId('graph-pan-surface');
	await fireEvent.pointerDown(surface, { clientX: 500, clientY: 350 });
	await fireEvent.pointerMove(svg, { clientX: 400, clientY: 300 });
	await fireEvent.pointerUp(svg, { clientX: 400, clientY: 300 });
	const [x1, y1] = viewBoxOf(svg);
	expect(x1 !== x0 || y1 !== y0).toBe(true); // view panned
	expect(p.onSavePosition).not.toHaveBeenCalled(); // panning is not moving a node
});

test('a node drag still moves the node and does not pan the view', async () => {
	const p = props();
	const { getByTestId, getAllByTestId } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	rectMock(svg);
	const [x0, y0] = viewBoxOf(svg);
	const node = getAllByTestId('graph-node')[0];
	await fireEvent.pointerDown(node, { clientX: 200, clientY: 200 });
	await fireEvent.pointerMove(svg, { clientX: 600, clientY: 400 });
	await fireEvent.pointerUp(svg, { clientX: 600, clientY: 400 });
	expect(p.onSavePosition).toHaveBeenCalledTimes(1);
	expect(viewBoxOf(svg).slice(0, 2)).toEqual([x0, y0]); // view did NOT pan during a node drag
});

// --- Slice 5d: manual editing UI + the "Your note" tier ---------------------------------------

const manualNode: MindmapNode = {
	id: 'm1', category: 'Values', ai_label: '', clinician_label: 'Wants stability',
	state: 'confirmed', quote: '', verification_stage: '', origin: 'clinician',
	pos_x: null, pos_y: null, groundings: []
};

test('a clinician-authored node carries data-origin="clinician", a "Your note" chip, and no AI badge', () => {
	const { getAllByTestId, getByTestId, queryAllByTestId } = render(MindmapGraph, {
		props: props({ nodes: [manualNode], connections: [] })
	});
	const node = getAllByTestId('graph-node')[0];
	expect(node.getAttribute('data-origin')).toBe('clinician');
	expect(node.getAttribute('data-ai-suggested')).toBe('false');
	expect(getByTestId('node-your-note')).toBeTruthy();
	expect(queryAllByTestId('graph-node-weight')).toHaveLength(0);
});

test('an AI node defaults data-origin to "ai" and never shows the "Your note" chip', () => {
	const { getAllByTestId, queryByTestId } = render(MindmapGraph, { props: props() });
	const node = getAllByTestId('graph-node')[0]; // n1, origin absent
	expect(node.getAttribute('data-origin')).toBe('ai');
	expect(queryByTestId('node-your-note')).toBeNull();
});

test('the detail panel says "Written by you" for a clinician node instead of a quote block', async () => {
	const { getAllByTestId, findByTestId, queryByTestId } = render(MindmapGraph, {
		props: props({ nodes: [manualNode], connections: [] })
	});
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const detail = await findByTestId('graph-detail');
	expect(detail.textContent).toMatch(/written by you/i);
	expect(queryByTestId('graph-detail-quote')).toBeNull();
});

test('the detail panel still leads with the verbatim quote for an AI node (unchanged)', async () => {
	const { getAllByTestId, findByTestId } = render(MindmapGraph, { props: props() });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	expect(await findByTestId('graph-detail-quote')).toBeTruthy();
});

// --- honesty regression: an AI node whose only grounding was purged at sign must never assert
// "(fact)" over nothing, and must never render sage chrome around an empty quote. ---
const purgedQuoteNode: MindmapNode = {
	id: 'n4', category: 'Beliefs', ai_label: 'Sees herself as a burden', clinician_label: null,
	state: 'unconfirmed', quote: '', verification_stage: '', pos_x: null, pos_y: null, groundings: [],
	source_absence: { reason: 'deleted' }
};

test('an AI node with an empty (purged) quote never shows the "(fact)" eyebrow, never renders sage chrome, and shows a grey honest absence line', async () => {
	const { getAllByTestId, findByTestId, queryByTestId, container } = render(MindmapGraph, {
		props: props({ nodes: [purgedQuoteNode], connections: [] })
	});
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const detail = await findByTestId('graph-detail');
	expect(detail.textContent).not.toMatch(/\(fact\)/i);
	expect(queryByTestId('graph-detail-quote')).toBeNull();
	expect(container.querySelector('.border-sage')).toBeNull();
	expect(container.querySelector('.bg-sage-soft')).toBeNull();
	const absence = await findByTestId('graph-detail-quote-absent');
	expect(absence.textContent).toMatch(/has been deleted/i);
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

// Task 12: delete-on-demand (this slice) makes "deleted when you signed" false in a reachable
// case — a quote can be destroyed weeks after signing, not only at sign time. Neither the act nor
// the date can be named on the card either (see `$lib/mindmap/absence`).
test('a quote destroyed by delete-on-demand is not described as deleted at signing', async () => {
	const { getAllByTestId, findByTestId } = render(MindmapGraph, {
		props: props({ nodes: [purgedQuoteNode], connections: [] })
	});
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const absence = await findByTestId('graph-detail-quote-absent');
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

test('an unknown absence reason makes no claim about what happened', async () => {
	const unknownNode: MindmapNode = { ...purgedQuoteNode, id: 'n5', source_absence: { reason: 'unknown' } };
	const { getAllByTestId, findByTestId } = render(MindmapGraph, {
		props: props({ nodes: [unknownNode], connections: [] })
	});
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	const absence = await findByTestId('graph-detail-quote-absent');
	expect(absence.textContent).not.toMatch(/deleted/i);
	expect(absence.textContent).not.toMatch(/when you signed/i);
});

test('a clinician-authored node never reports a deletion, on the card or in the detail panel', async () => {
	const { getAllByTestId, findByTestId, queryByTestId } = render(MindmapGraph, {
		props: props({ nodes: [manualNode], connections: [] })
	});
	const node = getAllByTestId('graph-node')[0];
	expect(queryByTestId('node-quote-absent')).toBeNull();
	await fireEvent.click(node);
	await findByTestId('graph-detail');
	expect(queryByTestId('graph-detail-quote-absent')).toBeNull();
});

test('the legend no longer claims a purged quote was "deleted when you signed"', () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const legend = getByTestId('graph-legend');
	expect(legend.textContent).not.toMatch(/deleted when you signed/i);
});

// Fix-wave round 2, Important 2: the CARD ITSELF (no click needed) painted a sage
// "❝ quote-backed" glyph on every non-clinician node regardless of whether a quote
// existed — more prominent than the detail panel, and invisible to sage-CSS-class
// assertions because it's an inline SVG `fill`, not a Tailwind class.
test('a node with an empty (purged) quote never shows the on-card "quote-backed" glyph, and shows a grey "no source text" glyph instead', () => {
	const { getAllByTestId, queryByTestId, getByTestId } = render(MindmapGraph, {
		props: props({ nodes: [purgedQuoteNode], connections: [] })
	});
	const node = getAllByTestId('graph-node')[0];
	expect(queryByTestId('node-quote-backed')).toBeNull();
	expect(node.textContent).not.toMatch(/quote-backed/i);
	const absentGlyph = getByTestId('node-quote-absent');
	expect(absentGlyph.textContent).toMatch(/no source text/i);
	expect(absentGlyph.getAttribute('fill')).not.toBe('#4f6b49'); // not the sage glyph color
});

test('a node WITH a quote still shows the on-card "quote-backed" glyph (unchanged)', () => {
	const { getAllByTestId, queryByTestId } = render(MindmapGraph, { props: props() });
	const node = getAllByTestId('graph-node')[0]; // n1, has a quote
	expect(node.textContent).toMatch(/quote-backed/i);
	expect(queryByTestId('node-quote-absent')).toBeNull();
});

test('a manual connection is marked "yours" in its detail, with no fabricated AI reasoning', async () => {
	const manualConn: MindmapConnection = {
		id: 'mc1', from_node_id: 'n1', to_node_id: 'n2', from_label: 'Must be perfect', to_label: 'Wants approval',
		ai_reasoning: '', ai_suggested: false, state: 'confirmed'
	};
	const { getByTestId, findByTestId, queryByTestId } = render(MindmapGraph, {
		props: props({ connections: [manualConn] })
	});
	await fireEvent.click(getByTestId('graph-edge'));
	expect(await findByTestId('connection-manual')).toBeTruthy();
	expect(queryByTestId('graph-detail-reasoning')).toBeNull();
});

test('the Delete control requires a confirm click before calling onDeleteNode', async () => {
	const p = props();
	const { getAllByTestId, findByTestId } = render(MindmapGraph, { props: p });
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	await fireEvent.click(await findByTestId('mindmap-delete-node'));
	expect(p.onDeleteNode).not.toHaveBeenCalled();
	await fireEvent.click(await findByTestId('mindmap-delete-confirm'));
	expect(p.onDeleteNode).toHaveBeenCalledWith('n1');
});

// --- Task 4: unsaved drags survive a background nodes refresh -----------------------------------

test('a nodes refresh mid-drag does not move the node under the pointer', async () => {
	// `normPos` already resolves `dragOverride` ahead of `n.pos_x/pos_y` (:301), so a `nodes`
	// prop replacement mid-drag — e.g. a background re-read triggered elsewhere while she is
	// dragging — should not be able to move the node out from under the pointer. Regression guard.
	//
	// Review fix (Finding 1): the previous version of this test read its "before" baseline AFTER
	// the drag, so it only proved "rerendering with identical nodes leaves a transform alone" —
	// trivially true whether or not the drag itself had any effect (n1's pos_x/pos_y are both
	// null, so an inert drag and a working one both fall back to the same computed layout
	// position). The baseline must be taken BEFORE the drag, so the test first proves the drag
	// actually moved the node, and only then proves the refresh didn't move it back.
	const p = props();
	const { getByTestId, getAllByTestId, rerender } = render(MindmapGraph, { props: p });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	rectMock(svg);
	const node = getAllByTestId('graph-node')[0];
	const resting = node.getAttribute('transform'); // n1's position before any drag

	await fireEvent.pointerDown(node, { clientX: 100, clientY: 100 });
	await fireEvent.pointerMove(svg, { clientX: 500, clientY: 350 });
	const dragged = getAllByTestId('graph-node')[0].getAttribute('transform');
	expect(dragged).not.toEqual(resting); // the drag actually moved the node

	// A refresh lands mid-drag: the SAME nodes, refetched, carrying their ORIGINAL saved
	// pos_x/pos_y — unaware of the in-flight drag.
	await rerender({ ...p, nodes: nodes.map((n) => ({ ...n })) });

	const after = getAllByTestId('graph-node')[0].getAttribute('transform');
	expect(after).toEqual(dragged); // the refresh did not clobber the in-flight drag

	await fireEvent.pointerUp(svg, { clientX: 500, clientY: 350 });
});

test('the legend documents the clinician-authored tier', () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const legend = getByTestId('graph-legend');
	expect(legend.textContent).toMatch(/written by you/i);
});

test('panning cannot strand the content off-view (the view stays within content bounds)', async () => {
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const svg = getByTestId('mindmap-graph').querySelector('svg')!;
	rectMock(svg);
	const surface = getByTestId('graph-pan-surface');
	for (let i = 0; i < 12; i++) {
		await fireEvent.pointerDown(surface, { clientX: 0, clientY: 0 });
		await fireEvent.pointerMove(svg, { clientX: 1000, clientY: 700 });
		await fireEvent.pointerUp(svg, { clientX: 1000, clientY: 700 });
	}
	const [x, y, w, h] = (svg.getAttribute('viewBox') ?? '').split(/\s+/).map(Number);
	expect(x).toBeGreaterThanOrEqual(-0.01);
	expect(x + w).toBeLessThanOrEqual(1000 + 0.01);
	expect(y).toBeGreaterThanOrEqual(-0.01);
	expect(y + h).toBeLessThanOrEqual(700 + 0.01);
});

// --- Slice 5e: copy the map as a tier-honest text outline --------------------------------------

test('Copy text builds the tier-honest outline and writes it to the clipboard', async () => {
	const write = vi.fn().mockResolvedValue(undefined);
	vi.stubGlobal('ClipboardItem', class { constructor(public items: unknown) {} } as never);
	Object.assign(navigator, { clipboard: { write } });
	const nodes = [{ id: 'a', category: 'Values', ai_label: '', clinician_label: 'Wants stability', state: 'confirmed', quote: '', origin: 'clinician' }];
	const { getByTestId } = render(MindmapGraph, { props: { nodes, connections: [], onPatchNode: vi.fn(), onPatchConnection: vi.fn(), onSavePosition: vi.fn(), onResetLayout: vi.fn(), onDeleteNode: vi.fn(), title: 'Client 1' } as never });
	await fireEvent.click(getByTestId('copy-mindmap-text'));
	expect(write).toHaveBeenCalled();
});

test('Print fits the view, scopes the print CSS via a marker class, and calls window.print', async () => {
	// asserted INSIDE the window.print stub: the marker class must be present at the moment
	// print() is actually invoked, since that's the class app.css's @media print block is scoped
	// behind (a print anywhere else, with no class, must be completely unaffected).
	let hadClassAtCallTime = false;
	const print = vi.fn(() => {
		hadClassAtCallTime = document.documentElement.classList.contains('printing-mindmap');
	});
	vi.stubGlobal('print', print);
	const nodes = [{ id: 'a', category: 'Beliefs', ai_label: 'X', clinician_label: null, state: 'confirmed', quote: 'q', origin: 'ai' }];
	const { getByTestId } = render(MindmapGraph, { props: { nodes, connections: [], onPatchNode: vi.fn(), onPatchConnection: vi.fn(), onSavePosition: vi.fn(), onResetLayout: vi.fn(), onDeleteNode: vi.fn(), title: 'Client 1', date: '2026-07-22' } as never });
	await fireEvent.click(getByTestId('print-mindmap'));
	expect(print).toHaveBeenCalled();
	expect(hadClassAtCallTime).toBe(true);
	// the print header (client + date) is present in the DOM for the print layout
	expect(getByTestId('mindmap-print-header').textContent).toMatch(/Client 1/);
});

test('Print forces the legend open even if the clinician had collapsed it', async () => {
	vi.stubGlobal('print', vi.fn());
	const { getByTestId } = render(MindmapGraph, { props: props() });
	const legend = getByTestId('graph-legend') as HTMLDetailsElement;
	legend.open = false; // simulate the clinician having collapsed "How to read this map"
	await fireEvent.click(getByTestId('print-mindmap'));
	// the printed handout's tier markers are meaningless without this legend content
	expect(legend.open).toBe(true);
});

test('Print clears an active node selection so the transient detail panel does not print', async () => {
	vi.stubGlobal('print', vi.fn());
	const { getAllByTestId, getByTestId, queryByTestId, findByTestId } = render(MindmapGraph, {
		props: props()
	});
	await fireEvent.click(getAllByTestId('graph-node')[0]);
	// selecting first: the detail panel (verbatim quote / session date) is showing
	expect(await findByTestId('graph-detail')).toBeTruthy();
	await fireEvent.click(getByTestId('print-mindmap'));
	// a client handout should be just the map + header + legend — no transient session detail
	expect(queryByTestId('graph-detail')).toBeNull();
});

test('Export PNG serializes the graph svg and triggers a download', async () => {
	const serialize = vi.fn().mockReturnValue('<svg/>');
	vi.stubGlobal('XMLSerializer', class { serializeToString = serialize } as never);
	const nodes = [{ id: 'a', category: 'Beliefs', ai_label: 'X', clinician_label: null, state: 'confirmed', quote: 'q', origin: 'ai' }];
	const { getByTestId } = render(MindmapGraph, { props: { nodes, connections: [], onPatchNode: vi.fn(), onPatchConnection: vi.fn(), onSavePosition: vi.fn(), onResetLayout: vi.fn(), onDeleteNode: vi.fn(), title: 'Client 1' } as never });
	await fireEvent.click(getByTestId('export-mindmap-png'));
	expect(serialize).toHaveBeenCalled();
});

test('Export PNG lands in the honest error state on a null toBlob result (never a silent no-op)', async () => {
	// Drive the export all the way to canvas.toBlob (rather than only asserting serialize was
	// called, as the test above does): stub XMLSerializer + Image (jsdom never fires img
	// on{load,error} for a data: URL) + HTMLCanvasElement.getContext (jsdom has no 2D context
	// without the optional `canvas` package) so the code actually reaches toBlob, then make
	// toBlob call back with null — the exact failure this test guards against silently no-op'ing.
	const serialize = vi.fn().mockReturnValue('<svg/>');
	vi.stubGlobal('XMLSerializer', class { serializeToString = serialize } as never);
	class FakeImage {
		onload: (() => void) | null = null;
		onerror: ((e?: unknown) => void) | null = null;
		set src(_v: string) { this.onload?.(); } // fire synchronously — no real image decode in jsdom
	}
	vi.stubGlobal('Image', FakeImage as never);
	const getContextSpy = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
		fillStyle: '', fillRect: () => {}, drawImage: () => {}, font: '', fillText: () => {}
	} as never);
	const toBlobSpy = vi
		.spyOn(HTMLCanvasElement.prototype, 'toBlob')
		.mockImplementation((cb: (b: Blob | null) => void) => cb(null));
	const nodes = [{ id: 'a', category: 'Beliefs', ai_label: 'X', clinician_label: null, state: 'confirmed', quote: 'q', origin: 'ai' }];
	const { getByTestId } = render(MindmapGraph, { props: { nodes, connections: [], onPatchNode: vi.fn(), onPatchConnection: vi.fn(), onSavePosition: vi.fn(), onResetLayout: vi.fn(), onDeleteNode: vi.fn(), title: 'Client 1' } as never });
	await fireEvent.click(getByTestId('export-mindmap-png'));
	await waitFor(() => {
		expect(getByTestId('export-mindmap-png').textContent).toContain('Export failed');
	});
	getContextSpy.mockRestore();
	toBlobSpy.mockRestore();
});

// ── whose CLAIM vs whose WORDS: two separate signals, on a card that shows only one ──
//
// `data-ai-suggested` / the amber "AI" pill answer whose CLAIM this is, and endorsement
// deliberately retires them (matching export.ts::nodeTier). But confirming a node does not
// rewrite its label: the words on a confirmed node she never reworded are still the model's.
// The graph used to drop every AI signal on confirm, leaving a lone green check — which the
// LIST view never did, because its badge keys on `clinician_label == null` regardless of
// state. On the surface built to keep that distinction visible, the graph said less than the
// list about the same node.

test('a confirmed node she never reworded still shows whose WORDS these are', () => {
	const confirmedAiWorded: MindmapNode[] = [
		{ id: 'c1', category: 'Needs', ai_label: 'Wants approval', clinician_label: null,
		  state: 'confirmed', quote: 'I need them to like me', verification_stage: 'exact',
		  pos_x: 0.2, pos_y: 0.3 }
	];
	const { getByTestId, getAllByTestId } = render(MindmapGraph, {
		props: props({ nodes: confirmedAiWorded, connections: [] })
	});
	// the endorsement mark is right and stays
	expect(getAllByTestId('graph-node')[0].getAttribute('data-node-state')).toBe('confirmed');
	// ...and so does the fact that she did not write these words
	expect(getByTestId('node-ai-worded')).toBeTruthy();
});

test('rewording a confirmed node in her own words retires the WORDS marker', () => {
	const reworded: MindmapNode[] = [
		{ id: 'c1', category: 'Needs', ai_label: 'Wants approval', clinician_label: 'Needs to feel wanted',
		  state: 'confirmed', quote: 'I need them to like me', verification_stage: 'exact',
		  pos_x: 0.2, pos_y: 0.3 }
	];
	const { queryByTestId } = render(MindmapGraph, { props: props({ nodes: reworded, connections: [] }) });
	expect(queryByTestId('node-ai-worded')).toBeNull();
});

test('a clinician-authored node never carries the AI words marker', () => {
	const hers: MindmapNode[] = [
		{ id: 'c1', category: 'Needs', ai_label: '', clinician_label: 'Needs to feel wanted',
		  state: 'confirmed', quote: '', verification_stage: 'none', origin: 'clinician',
		  pos_x: 0.2, pos_y: 0.3 }
	];
	const { queryByTestId } = render(MindmapGraph, { props: props({ nodes: hers, connections: [] }) });
	expect(queryByTestId('node-ai-worded')).toBeNull();
});
