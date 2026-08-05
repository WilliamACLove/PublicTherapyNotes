// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { describe, expect, test } from 'vitest';
import { buildMindmapOutline, PNG_CAPTION } from './export';
import type { MindmapNode, MindmapConnection } from '$lib/api/mindmap';

function node(p: Partial<MindmapNode>): MindmapNode {
	return {
		id: 'n', category: 'Beliefs', ai_label: '', clinician_label: null, state: 'unconfirmed',
		quote: '', verification_stage: '', origin: 'ai', ...p
	} as MindmapNode;
}

describe('buildMindmapOutline', () => {
	test('marks an unconfirmed AI node with its tier + verbatim quote', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', category: 'Beliefs', ai_label: 'Perfectionism', state: 'unconfirmed', quote: 'she must be perfect' })],
			[], {}
		);
		expect(plain).toMatch(/Perfectionism — AI-suggested \(unconfirmed\)/);
		expect(plain).toMatch(/"she must be perfect"/);
	});

	test('marks a confirmed AI node as confirmed with its quote', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', ai_label: 'Coping skill', state: 'confirmed', quote: 'I went for a walk' })], [], {}
		);
		expect(plain).toMatch(/Coping skill — confirmed/);
		expect(plain).toMatch(/"I went for a walk"/);
	});

	test('marks a clinician-authored node "Your note" with NO quote', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', category: 'Values', origin: 'clinician', clinician_label: 'Wants stability', state: 'confirmed', quote: '' })], [], {}
		);
		expect(plain).toMatch(/Wants stability — Your note \(written by you\)/);
		expect(plain).not.toMatch(/Wants stability.*"/); // no quote block for a manual node
	});

	test('a reworded AI node keeps its AI/confirmed tier (NOT "Your note")', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', ai_label: 'AI framing', clinician_label: 'My wording', origin: 'ai', state: 'confirmed', quote: 'q' })], [], {}
		);
		expect(plain).toMatch(/My wording — confirmed/);      // clinician wording, AI tier
		expect(plain).not.toMatch(/My wording — Your note/);
	});

	test('excludes dismissed nodes', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', ai_label: 'Gone', state: 'dismissed', quote: 'x' }),
			 node({ id: 'b', ai_label: 'Kept', state: 'confirmed', quote: 'y' })], [], {}
		);
		expect(plain).toMatch(/Kept/);
		expect(plain).not.toMatch(/Gone/);
	});

	test('lists connections with their tier; a manual connection is "yours"', () => {
		const nodes = [node({ id: 'a', ai_label: 'A', state: 'confirmed', quote: 'qa' }),
					   node({ id: 'b', ai_label: 'B', state: 'confirmed', quote: 'qb' })];
		const conns: MindmapConnection[] = [
			{ id: 'c1', from_node_id: 'a', to_node_id: 'b', from_label: 'A', to_label: 'B', ai_reasoning: '', ai_suggested: false, state: 'confirmed' }
		];
		const { plain } = buildMindmapOutline(nodes, conns, {});
		expect(plain).toMatch(/A ↔ B — yours/);
	});

	test('includes the title/date header and a legend footer', () => {
		const { plain } = buildMindmapOutline([node({ id: 'a', ai_label: 'X', state: 'confirmed', quote: 'q' })], [], { title: 'Client 1', date: '2026-07-22' });
		expect(plain).toMatch(/Client 1/);
		expect(plain).toMatch(/2026-07-22/);
		expect(plain.toLowerCase()).toMatch(/legend|verbatim/); // the honesty caption
	});
});

// Task 12: the exported PNG carries its own tier caption (the graph's own strokes/colors don't
// survive as a shareable, self-explaining image otherwise) — but the caption never explained the
// "no source text" on-card marker, so a shared PNG could show it with nothing to explain it.
describe('PNG_CAPTION', () => {
	test('explains the no-source-text marker', () => {
		expect(PNG_CAPTION.join(' ')).toMatch(/no source text/i);
	});

	test('never claims a purged quote was deleted at signing', () => {
		expect(PNG_CAPTION.join(' ')).not.toMatch(/deleted when you signed/i);
	});

	// The exported artifact outlives the app, so it must not say LESS than the screen. The graph
	// marks a confirmed node she never reworded with "AI words" (MindmapGraph::isAiWorded); a
	// printout reading only "confirmed" would drop, on the copy that leaves the building, the
	// fact that the sentence is the model's.
	test('a confirmed node she never reworded carries the AI-words tier', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', ai_label: 'Wants approval', clinician_label: null, state: 'confirmed',
				quote: 'I need them to like me' })], [], {}
		);
		expect(plain).toMatch(/Wants approval — confirmed · AI words/);
	});

	test('a confirmed node she reworded is plain "confirmed" — the words are hers', () => {
		const { plain } = buildMindmapOutline(
			[node({ id: 'a', ai_label: 'Wants approval', clinician_label: 'Needs to feel wanted',
				state: 'confirmed', quote: 'I need them to like me' })], [], {}
		);
		expect(plain).toMatch(/Needs to feel wanted — confirmed(?! · AI words)/);
	});
});
