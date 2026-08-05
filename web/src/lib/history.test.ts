// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test } from 'vitest';
import { amendsId, sessionDate, rowDate, formatSessionDate, buildHistory } from './history';
import type { Activity } from '$lib/api/activities';

function act(over: Partial<Activity>): Activity {
	return {
		id: 'a', client_id: 'c1', type: 'session_note', status: 'signed',
		inputs: { session_date: '2026-07-10' }, ai_draft: null, final_content: 'note',
		provenance: null, format: 'PIRP', minimum_inference_tier: 1,
		created_at: '2026-07-10T10:00:00+00:00', updated_at: '2026-07-10T10:00:00+00:00',
		...over
	};
}

test('amendsId reads provenance.amends_id, else null', () => {
	expect(amendsId(act({ provenance: { amends_id: 'p1' } }))).toBe('p1');
	expect(amendsId(act({ provenance: null }))).toBe(null);
	expect(amendsId(act({ provenance: { other: 1 } }))).toBe(null);
});

test('sessionDate / rowDate fall back to created_at', () => {
	expect(sessionDate(act({ inputs: { session_date: '2026-07-05' } }))).toBe('2026-07-05');
	expect(sessionDate(act({ inputs: {} }))).toBe(null);
	expect(rowDate(act({ inputs: {}, created_at: '2026-07-01T09:00:00+00:00' }))).toBe('2026-07-01T09:00:00+00:00');
});

test('formatSessionDate is deterministic, no leading zero on the day', () => {
	expect(formatSessionDate('2026-07-05')).toBe('Jul 5, 2026');
	expect(formatSessionDate('2026-12-12T10:00:00+00:00')).toBe('Dec 12, 2026');
	expect(formatSessionDate('not-a-date')).toBe('not-a-date');
});

test('buildHistory sorts heads by session date, newest first', () => {
	const chains = buildHistory([
		act({ id: 'old', inputs: { session_date: '2026-07-05' } }),
		act({ id: 'new', inputs: { session_date: '2026-07-12' } })
	]);
	expect(chains.map((c) => c.head.id)).toEqual(['new', 'old']);
	expect(chains.every((c) => c.priorVersions.length === 0)).toBe(true);
});

test('buildHistory groups an amendment chain: head = the un-superseded note, priors newest-first', () => {
	// parent (amended) <- child (signed) <- grandchild (draft, newest)
	const chains = buildHistory([
		act({ id: 'parent', status: 'amended', created_at: '2026-07-10T10:00:00+00:00' }),
		act({ id: 'child', status: 'amended', provenance: { amends_id: 'parent' }, created_at: '2026-07-10T11:00:00+00:00' }),
		act({ id: 'grandchild', status: 'draft', provenance: { amends_id: 'child' }, created_at: '2026-07-10T12:00:00+00:00' })
	]);
	expect(chains.length).toBe(1);
	expect(chains[0].head.id).toBe('grandchild');
	expect(chains[0].priorVersions.map((p) => p.id)).toEqual(['child', 'parent']);
});

test('buildHistory tolerates a dangling amends_id (parent not in the list)', () => {
	const chains = buildHistory([
		act({ id: 'child', status: 'signed', provenance: { amends_id: 'missing' } })
	]);
	expect(chains.length).toBe(1);
	expect(chains[0].head.id).toBe('child');
	expect(chains[0].priorVersions).toEqual([]);
});
