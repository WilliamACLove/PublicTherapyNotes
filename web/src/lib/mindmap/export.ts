// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
/**
 * Slice 5e: turn a mindmap into a tier-honest text outline for sharing (copy / the light HTML
 * clipboard flavor). Pure — no DOM. WYSIWYG: excludes dismissed nodes and connections with a
 * hidden endpoint, and states each node's/connection's tier explicitly so an exported copy can
 * never present an AI-suggested item as confirmed or as the clinician's own. A reworded AI node
 * uses the clinician's wording but keeps its AI/confirmed tier (authorship of the label ≠ the
 * node's tier) — label authorship rides alongside as `nodeWords`, never folded into the tier.
 * Keep the tier vocabulary in sync with MindmapGraph's legend.
 */
import { MINDMAP_FRAMEWORKS, type MindmapConnection, type MindmapNode } from '$lib/api/mindmap';

const CATEGORY_ORDER: string[] = Object.values(MINDMAP_FRAMEWORKS).flatMap((f) => f.categories);
const LEGEND =
	'Legend: confirmed = the therapist endorsed it · confirmed · AI words = she endorsed the point but the ' +
	'wording is still the model\'s · AI-suggested (unconfirmed) = the model proposed ' +
	'it, not yet reviewed · Your note = written by the therapist · quotes are verbatim from the note the therapist approved.';

/** MindmapGraph's PNG export caption (Slice 5e), drawn beneath the rasterized graph so a shared
 * image stays interpretable once it leaves the app — the graph's own tier markers (solid/dashed
 * strokes, "Your note", quote glyph) rasterize with the SVG; this caption is what explains them.
 * Exported (not a local const in MindmapGraph.svelte) so its copy is unit-testable on its own,
 * same reasoning as `$lib/mindmap/absence`: a claim like this needs a test that doesn't require
 * rendering a canvas. Task 12: added the "no source text" line — the on-card marker (see
 * `ABSENCE_GLYPH` in `$lib/mindmap/absence`) used to reach an exported PNG with nothing explaining
 * it. */
export const PNG_CAPTION = [
	'Insight map',
	'',
	'confirmed = therapist-endorsed · AI words = endorsed by her, still worded by the model',
	'dashed = AI-suggested, unconfirmed',
	'Your note = written by the therapist · quotes are verbatim from the note the therapist approved',
	'no source text = the material a node was drawn from is no longer stored; open the node for the reason'
];

function nodeLabel(n: MindmapNode): string {
	return (n.clinician_label ?? n.ai_label ?? '').trim();
}

function nodeTier(n: MindmapNode): string {
	if (n.origin === 'clinician') return 'Your note (written by you)';
	if (n.state === 'confirmed') return 'confirmed';
	return 'AI-suggested (unconfirmed)';
}

/** Whose WORDS the label is — kept OUT of `nodeTier` on purpose, because the tier is whose CLAIM
 *  it is and this module's contract is that the two are independent ("authorship of the label ≠
 *  the node's tier"). Only surfaced where the tier alone would overstate: a CONFIRMED node the
 *  therapist never reworded is her claim in the model's sentence, and an export reading just
 *  "confirmed" would claim more for her than the screen does. Mirrors MindmapGraph::isAiWorded. */
function nodeWords(n: MindmapNode): string {
	const aiWorded = n.origin !== 'clinician' && n.clinician_label == null;
	return n.state === 'confirmed' && aiWorded ? ' · AI words' : '';
}

function connTier(c: MindmapConnection): string {
	if (c.ai_suggested === false) return 'yours';
	if (c.state === 'confirmed') return 'confirmed';
	return 'AI-suggested';
}

function esc(s: string): string {
	return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

export function buildMindmapOutline(
	nodes: MindmapNode[],
	connections: MindmapConnection[],
	opts: { title?: string; date?: string } = {}
): { plain: string; html: string } {
	const live = nodes.filter((n) => n.state !== 'dismissed');
	const liveIds = new Set(live.map((n) => n.id));
	const conns = connections.filter((c) => liveIds.has(c.from_node_id) && liveIds.has(c.to_node_id));
	const cats = Array.from(new Set([...CATEGORY_ORDER, ...live.map((n) => n.category)])).filter((c) =>
		live.some((n) => n.category === c)
	);

	const header = ['Insight map', opts.title, opts.date].filter(Boolean).join(' · ');
	const pLines: string[] = [header, ''];
	const hParts: string[] = [`<h2>${esc(header)}</h2>`];

	for (const cat of cats) {
		pLines.push(`${cat}:`);
		hParts.push(`<h3>${esc(cat)}</h3><ul>`);
		for (const n of live.filter((x) => x.category === cat)) {
			const label = nodeLabel(n);
			const tier = nodeTier(n) + nodeWords(n);
			const q = n.origin === 'clinician' ? '' : (n.quote ? ` · "${n.quote}"` : '');
			pLines.push(`  - ${label} — ${tier}${q}`);
			hParts.push(`<li>${esc(label)} — <em>${esc(tier)}</em>${q ? ` · "${esc(n.quote)}"` : ''}</li>`);
		}
		pLines.push('');
		hParts.push('</ul>');
	}

	if (conns.length) {
		pLines.push('Connections:');
		hParts.push('<h3>Connections</h3><ul>');
		for (const c of conns) {
			pLines.push(`  - ${c.from_label} ↔ ${c.to_label} — ${connTier(c)}`);
			hParts.push(`<li>${esc(c.from_label)} ↔ ${esc(c.to_label)} — <em>${esc(connTier(c))}</em></li>`);
		}
		pLines.push('');
		hParts.push('</ul>');
	}

	pLines.push(LEGEND);
	hParts.push(`<p><small>${esc(LEGEND)}</small></p>`);

	return { plain: pLines.join('\n'), html: hParts.join('\n') };
}
