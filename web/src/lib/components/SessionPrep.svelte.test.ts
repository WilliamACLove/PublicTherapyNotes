// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import SessionPrep from './SessionPrep.svelte';
import * as api from '$lib/api/mindmap';
import type { MindmapNode, MindmapConnection, MindmapReinforcement } from '$lib/api/mindmap';
import { ui } from '$lib/stores/ui.svelte';

vi.mock('$lib/api/mindmap', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/mindmap')>();
	return {
		...actual,
		getClientMindmap: vi.fn(),
		getClientReinforcements: vi.fn(),
		getClientConnections: vi.fn(),
		patchMindmapNode: vi.fn(),
		patchReinforcement: vi.fn(),
		patchConnection: vi.fn()
	};
});

const newNode: MindmapNode = {
	id: 'n-new', category: 'Beliefs', ai_label: 'Must be perfect', clinician_label: null,
	state: 'unconfirmed', quote: 'she must be perfect', verification_stage: 'exact',
	pos_x: null, pos_y: null, source_activity_id: 'a2', session_date: '2026-07-08'
};
const oldNode: MindmapNode = { ...newNode, id: 'n-old', quote: 'i avoid new things', session_date: '2026-07-01' };
const nullNode: MindmapNode = { ...newNode, id: 'n-null', quote: 'no date here', session_date: null };
const reinforcement: MindmapReinforcement = {
	id: 'r1', target_node_id: 'x', target_label: 'Sees herself as a burden', category: 'Beliefs',
	quote: 'i feel like a burden', ai_reasoning: 'restates the burden theme', verification_stage: 'exact',
	session_date: '2026-07-08', state: 'suggested'
};
const newReinforcement: MindmapReinforcement = {
	...reinforcement, id: 'r-new', quote: 'the burden theme feels stronger this week', session_date: '2026-07-15'
};
const conn: MindmapConnection = {
	id: 'c1', from_node_id: 'n-new', to_node_id: 'n-old', from_label: 'Must be perfect',
	to_label: 'Avoids new things', ai_reasoning: 'perfectionism drives avoidance', ai_suggested: true, state: 'suggested'
};

beforeEach(() => {
	vi.mocked(api.getClientMindmap).mockReset().mockResolvedValue([]);
	vi.mocked(api.getClientReinforcements).mockReset().mockResolvedValue([]);
	vi.mocked(api.getClientConnections).mockReset().mockResolvedValue([]);
	vi.mocked(api.patchReinforcement).mockReset();
	vi.mocked(api.patchMindmapNode).mockReset();
	vi.mocked(api.patchConnection).mockReset();
});

test('groups latest-session items under "new this session" and older/null under "unfinished threads"', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([newNode, oldNode, nullNode]);
	const { findByTestId, getByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const neu = await findByTestId('session-prep-new');
	const unfinished = getByTestId('session-prep-unfinished');
	expect(neu.textContent).toContain('she must be perfect');      // 2026-07-08 = latest
	expect(unfinished.textContent).toContain('i avoid new things'); // older
	expect(unfinished.textContent).toContain('no date here');       // null date -> NOT "new this session"
	expect(neu.textContent).not.toContain('no date here');
});

// Fix-wave round 2, Minor 3: same defect class as the mindmap Critical — an unconfirmed node
// whose only grounding was purged at sign (quote: '') rendered "" — session <date>" unconditionally.
// Previously unreachable here (manual nodes are created confirmed, so every unconfirmed node used
// to be quote-backed); this slice's purge makes it reachable.
test('an unconfirmed node with an empty (purged) quote shows a grey absence line, never a fabricated quote', async () => {
	const purgedNode: MindmapNode = { ...newNode, id: 'n-purged', quote: '', source_absence: { reason: 'deleted' } };
	vi.mocked(api.getClientMindmap).mockResolvedValue([purgedNode]);
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const row = await findByTestId('session-prep-node');
	expect(row.querySelector('blockquote')).toBeNull();
	expect(row.textContent).not.toContain('— session 2026-07-08');
	const absence = row.querySelector('[data-testid="session-prep-quote-absent"]');
	expect(absence?.textContent).toMatch(/has been deleted/i);
	expect(absence?.textContent).not.toMatch(/when you signed/i);
});

// Task 12: delete-on-demand (this slice) makes "deleted when you signed" false in a reachable
// case — the card cannot name the act or date either (see `$lib/mindmap/absence`).
test('a quote destroyed by delete-on-demand is not described as deleted at signing', async () => {
	const purgedNode: MindmapNode = { ...newNode, id: 'n-purged2', quote: '', source_absence: { reason: 'deleted' } };
	vi.mocked(api.getClientMindmap).mockResolvedValue([purgedNode]);
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const row = await findByTestId('session-prep-node');
	const absence = row.querySelector('[data-testid="session-prep-quote-absent"]');
	expect(absence?.textContent).not.toMatch(/when you signed/i);
});

test('an unknown absence reason makes no claim about what happened', async () => {
	const node: MindmapNode = { ...newNode, id: 'n-unknown', quote: '', source_absence: { reason: 'unknown' } };
	vi.mocked(api.getClientMindmap).mockResolvedValue([node]);
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const row = await findByTestId('session-prep-node');
	const absence = row.querySelector('[data-testid="session-prep-quote-absent"]');
	expect(absence?.textContent).not.toMatch(/deleted/i);
	expect(absence?.textContent).not.toMatch(/when you signed/i);
});

// P3 DEFERRED-WORK item folded in here: SessionPrep was the only one of the four render surfaces
// missing the `origin === 'clinician'` guard the others have. A clinician-authored node
// serializes `quote: ''` (it never had one), so without the guard it fell into the same branch as
// a purged AI node and rendered a FABRICATED deletion event for a node that was never grounded.
test('a clinician-authored node never reports a deletion', async () => {
	const manual: MindmapNode = { ...newNode, id: 'n-manual', origin: 'clinician', quote: '', clinician_label: 'Wants stability' };
	vi.mocked(api.getClientMindmap).mockResolvedValue([manual]);
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const row = await findByTestId('session-prep-node');
	expect(row.querySelector('[data-testid="session-prep-quote-absent"]')).toBeNull();
});

// Review fix-wave (Task 12 follow-up): silence was strictly better than the fabricated deletion
// it replaced, but a blank quote slot with no positive marker reads as "an AI node whose quote is
// missing" — the opposite of the truth. Matches the wording the other three surfaces already use
// in this exact slot ("Your note" chip + "Written by you" line), rather than inventing a fourth
// phrasing. Also proves the label-area badge is now derived from origin, not incidentally from
// clinician_label always being set on a manual node.
test('a clinician-authored node shows the "Your note" chip and "Written by you" line', async () => {
	const manual: MindmapNode = { ...newNode, id: 'n-manual2', origin: 'clinician', quote: '', clinician_label: 'Wants stability' };
	vi.mocked(api.getClientMindmap).mockResolvedValue([manual]);
	const { findByTestId, getByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const row = await findByTestId('session-prep-node');
	expect(getByTestId('node-your-note')).toBeTruthy();
	expect(row.textContent).toMatch(/written by you/i);
});

test('an AI-suggested node never shows the "Your note" chip', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([newNode]);
	const { findByTestId, queryByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	await findByTestId('session-prep-node');
	expect(queryByTestId('node-your-note')).toBeNull();
});

test('a reinforcement dated the true-latest session is "new this session" even when no unconfirmed node shares that date', async () => {
	// The central 4b case: this session produced ONLY a reinforcement (no new unconfirmed node).
	// latestDate must consider the reinforcement's own session_date, not just node dates —
	// otherwise the older node's date wins and the just-generated reinforcement is falsely
	// demoted to "unfinished threads" while the header claims "new this session" over stale nodes.
	vi.mocked(api.getClientMindmap).mockResolvedValue([oldNode]);
	vi.mocked(api.getClientReinforcements).mockResolvedValue([newReinforcement]);
	const { findByTestId, getByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const neu = await findByTestId('session-prep-new');
	expect(neu.textContent).toContain('the burden theme feels stronger this week'); // the reinforcement's verbatim quote
	expect(neu.querySelector('h3')?.textContent).toContain('2026-07-15');          // header shows the TRUE latest date
	expect(neu.textContent).not.toContain('i avoid new things');                    // older node is not "new"
	const unfinished = getByTestId('session-prep-unfinished');
	expect(unfinished.textContent).toContain('i avoid new things');                 // older node demoted correctly
});

test('a suggested reinforcement shows the verbatim quote + confirm/reject wired to patchReinforcement', async () => {
	vi.mocked(api.getClientReinforcements).mockResolvedValue([reinforcement]);
	vi.mocked(api.patchReinforcement).mockResolvedValue({ ...reinforcement, state: 'confirmed' });
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	const row = await findByTestId('session-prep-reinforcement');
	expect(row.getAttribute('data-reinforcement-state')).toBe('suggested');
	expect(row.textContent).toContain('i feel like a burden');            // verbatim quote (fact)
	expect(row.textContent).toContain('Sees herself as a burden');        // target node
	await fireEvent.click(await findByTestId('session-prep-reinforcement-confirm'));
	expect(api.patchReinforcement).toHaveBeenCalledWith('r1', 'confirmed');
});

test('suggested connections get their own group; empty prep shows the calm state', async () => {
	vi.mocked(api.getClientConnections).mockResolvedValue([conn]);
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	expect(await findByTestId('session-prep-connections')).toBeTruthy();

	vi.mocked(api.getClientConnections).mockResolvedValue([]);
	const empty = render(SessionPrep, { props: { clientId: 'c2' } });
	expect(await empty.findByTestId('session-prep-empty')).toBeTruthy();
});

test('a fetch failure shows an honest error, not an empty "all clear" queue', async () => {
	vi.mocked(api.getClientReinforcements).mockRejectedValue(new Error('boom'));
	const { findByTestId } = render(SessionPrep, { props: { clientId: 'c1' } });
	expect(await findByTestId('session-prep-error')).toBeTruthy();
});

// --- Task 4: re-read node-absence state when source material changes elsewhere -----------------

test('a source change re-reads the queue without blanking it to a skeleton', async () => {
	vi.mocked(api.getClientMindmap).mockResolvedValue([newNode]);
	const { findByTestId, queryByTestId, findByText } = render(SessionPrep, {
		props: { clientId: 'c1' }
	});
	await findByTestId('session-prep-node');

	// The refresh is deliberately held open (a deferred promise) so the test observes the
	// genuinely in-flight state, rather than a same-tick assertion that would pass either way.
	let resolveRefresh: (nodes: MindmapNode[]) => void = () => {};
	vi.mocked(api.getClientMindmap).mockImplementation(
		() => new Promise<MindmapNode[]>((resolve) => { resolveRefresh = resolve; })
	);
	ui.bumpSourceRevision();
	await waitFor(() => expect(api.getClientMindmap).toHaveBeenCalledTimes(2));

	// The existing content stays mounted while the refresh is in flight.
	expect(queryByTestId('session-prep-loading')).toBeNull();
	expect(await findByTestId('session-prep-node')).toBeTruthy();

	resolveRefresh([{ ...newNode, quote: '', source_absence: { reason: 'deleted' } }]);
	await findByText('The material this was drawn from has been deleted.');
});
