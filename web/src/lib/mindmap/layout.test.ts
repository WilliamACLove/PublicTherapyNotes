// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { expect, test } from 'vitest';
import { computeLayout, contentSize, type LayoutNode, type LayoutEdge } from './layout';

const NODES: LayoutNode[] = [
	{ id: 'a', category: 'Beliefs' },
	{ id: 'b', category: 'Strategies' },
	{ id: 'c', category: 'Needs' },
	{ id: 'd', category: 'Values' },
	{ id: 'e', category: 'Narratives' }
];
const EDGES: LayoutEdge[] = [
	{ from_node_id: 'a', to_node_id: 'b' },
	{ from_node_id: 'a', to_node_id: 'c' }
];

test('computeLayout is deterministic — identical output across calls', () => {
	const p1 = computeLayout(NODES, EDGES);
	const p2 = computeLayout(NODES, EDGES);
	for (const n of NODES) {
		expect(p1.get(n.id)).toEqual(p2.get(n.id));
	}
});

test('all positions are within [0,1]', () => {
	const p = computeLayout(NODES, EDGES);
	for (const n of NODES) {
		const { x, y } = p.get(n.id)!;
		expect(x).toBeGreaterThanOrEqual(0);
		expect(x).toBeLessThanOrEqual(1);
		expect(y).toBeGreaterThanOrEqual(0);
		expect(y).toBeLessThanOrEqual(1);
	}
});

test('no two nodes occupy the same point', () => {
	const p = computeLayout(NODES, EDGES);
	const seen = new Set<string>();
	for (const n of NODES) {
		const { x, y } = p.get(n.id)!;
		const key = `${x.toFixed(4)},${y.toFixed(4)}`;
		expect(seen.has(key)).toBe(false);
		seen.add(key);
	}
});

test('handles trivial sizes', () => {
	expect(computeLayout([], []).size).toBe(0);
	const one = computeLayout([{ id: 'x', category: 'Needs' }], []);
	expect(one.get('x')).toEqual({ x: 0.5, y: 0.5 });
});

test('contentSize stays at the base for small maps and grows (sqrt) for large ones', () => {
	expect(contentSize(4)).toEqual({ w: 1000, h: 700 });
	expect(contentSize(8)).toEqual({ w: 1000, h: 700 });
	const big = contentSize(32); // sqrt(32/8) = 2
	expect(big.w).toBeCloseTo(2000, 0);
	expect(big.h).toBeCloseTo(1400, 0);
	expect(big.h / big.w).toBeCloseTo(700 / 1000, 6);
});
