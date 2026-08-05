// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Pure, DETERMINISTIC organic layout for the mindmap graph (Slice 3). No Math.random / Date.now:
 * a fixed radial seed ordered by category, relaxed by a fixed number of repulsion + edge-spring
 * iterations, then normalized to [0,1] by the bounding box. Same input -> identical output, so the
 * map is stable across reopens (it never silently rearranges). The therapist's saved positions
 * override these defaults in the component; this only places nodes that have never been arranged. */

export interface LayoutNode {
	id: string;
	category: string;
}
export interface LayoutEdge {
	from_node_id: string;
	to_node_id: string;
}

// Slice 5b: narrative5 then cbt — see web/src/lib/api/mindmap.ts::MINDMAP_FRAMEWORKS.
const CATEGORY_ORDER = [
	'Narratives', 'Beliefs', 'Strategies', 'Needs', 'Values',
	'Thoughts', 'Emotions', 'Behaviors', 'Triggers', 'Coping'
];

export function computeLayout(
	nodes: LayoutNode[],
	edges: LayoutEdge[]
): Map<string, { x: number; y: number }> {
	const out = new Map<string, { x: number; y: number }>();
	if (nodes.length === 0) return out;
	if (nodes.length === 1) {
		out.set(nodes[0].id, { x: 0.5, y: 0.5 });
		return out;
	}

	const CX = 500,
		CY = 500,
		R = 340;
	const ordered = [...nodes].sort(
		(a, b) => CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category)
	);
	const P = new Map<string, { x: number; y: number }>();
	ordered.forEach((node, i) => {
		const t = -Math.PI / 2 + (i / ordered.length) * 2 * Math.PI;
		P.set(node.id, { x: CX + R * Math.cos(t), y: CY + R * Math.sin(t) });
	});

	const ids = nodes.map((n) => n.id);
	const REP = 90000,
		SPRING = 0.02,
		L = 260;
	for (let it = 0; it < 300; it++) {
		const fx = new Map<string, number>();
		const fy = new Map<string, number>();
		ids.forEach((id) => {
			fx.set(id, 0);
			fy.set(id, 0);
		});
		for (let i = 0; i < ids.length; i++) {
			for (let j = i + 1; j < ids.length; j++) {
				const p = P.get(ids[i])!;
				const q = P.get(ids[j])!;
				const dx = p.x - q.x;
				const dy = p.y - q.y;
				const d = Math.hypot(dx, dy) || 1;
				const f = REP / (d * d);
				fx.set(ids[i], fx.get(ids[i])! + (dx / d) * f);
				fy.set(ids[i], fy.get(ids[i])! + (dy / d) * f);
				fx.set(ids[j], fx.get(ids[j])! - (dx / d) * f);
				fy.set(ids[j], fy.get(ids[j])! - (dy / d) * f);
			}
		}
		edges.forEach((e) => {
			const p = P.get(e.from_node_id);
			const q = P.get(e.to_node_id);
			if (!p || !q) return;
			const dx = q.x - p.x;
			const dy = q.y - p.y;
			const d = Math.hypot(dx, dy) || 1;
			const f = (d - L) * SPRING;
			fx.set(e.from_node_id, fx.get(e.from_node_id)! + (dx / d) * f * d);
			fy.set(e.from_node_id, fy.get(e.from_node_id)! + (dy / d) * f * d);
			fx.set(e.to_node_id, fx.get(e.to_node_id)! - (dx / d) * f * d);
			fy.set(e.to_node_id, fy.get(e.to_node_id)! - (dy / d) * f * d);
		});
		ids.forEach((id) => {
			const p = P.get(id)!;
			p.x += Math.max(-16, Math.min(16, fx.get(id)! * 0.0009));
			p.y += Math.max(-16, Math.min(16, fy.get(id)! * 0.0009));
			p.x = Math.max(60, Math.min(940, p.x));
			p.y = Math.max(60, Math.min(940, p.y));
		});
	}

	let minX = Infinity,
		maxX = -Infinity,
		minY = Infinity,
		maxY = -Infinity;
	ids.forEach((id) => {
		const p = P.get(id)!;
		minX = Math.min(minX, p.x);
		maxX = Math.max(maxX, p.x);
		minY = Math.min(minY, p.y);
		maxY = Math.max(maxY, p.y);
	});
	const spanX = maxX - minX || 1;
	const spanY = maxY - minY || 1;
	const pad = 0.08;
	ids.forEach((id) => {
		const p = P.get(id)!;
		out.set(id, {
			x: pad + (1 - 2 * pad) * ((p.x - minX) / spanX),
			y: pad + (1 - 2 * pad) * ((p.y - minY) / spanY)
		});
	});
	return out;
}

/** Slice 5a: the virtual content-canvas size, grown with node count so a large map keeps breathing
 * room instead of cramming into the base 1000×700. Node positions stay normalized [0,1]; this only
 * scales the pixel space those fractions map into (sqrt -> gentle growth). BASE = the count the base
 * canvas holds comfortably. */
export function contentSize(nodeCount: number): { w: number; h: number } {
	const BASE = 8;
	const scale = Math.max(1, Math.sqrt(nodeCount / BASE));
	return { w: 1000 * scale, h: 700 * scale };
}
