// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Typed wrappers for the Mindmap Slice-1 endpoints (see `services/api/app/mindmap_routes.py` +
 * `schemas.py::MindmapNodeOut`/`MindmapNodePatch`). Every node the API returns has already been
 * grounded against the session's capture text server-side — this layer never invents, filters
 * for relevance, or re-derives anything; the UI's only judgment call is hiding `dismissed` rows. */

import { httpJson, httpVoid } from './http';
import type { SourceAbsence } from '$lib/mindmap/absence';

/** The fixed Narrative-5 categories (`app/generation/mindmap.py::MINDMAP_CATEGORIES`). */
export const MINDMAP_CATEGORIES = ['Narratives', 'Beliefs', 'Strategies', 'Needs', 'Values'] as const;
export type MindmapCategory = (typeof MINDMAP_CATEGORIES)[number];

/** Slice 5b framework presets — keep in sync with services/api/app/generation/mindmap_frameworks.py. */
export const MINDMAP_FRAMEWORKS: Record<string, { name: string; categories: string[] }> = {
	narrative5: { name: 'Narrative 5', categories: ['Narratives', 'Beliefs', 'Strategies', 'Needs', 'Values'] },
	cbt: { name: 'CBT', categories: ['Thoughts', 'Emotions', 'Behaviors', 'Triggers', 'Coping'] }
};
export const DEFAULT_FRAMEWORK = 'narrative5';
export function frameworkCategories(id: string | null | undefined): string[] {
	return (MINDMAP_FRAMEWORKS[id ?? DEFAULT_FRAMEWORK] ?? MINDMAP_FRAMEWORKS[DEFAULT_FRAMEWORK]).categories;
}
/** PUT /clients/{id}/mindmap-framework — set the client's category framework preset. */
export function setClientFramework(clientId: string, framework: string): Promise<unknown> {
	return httpJson(`/api/clients/${clientId}/mindmap-framework`, { method: 'PUT', body: JSON.stringify({ framework }) });
}

export type MindmapNodeState = 'unconfirmed' | 'confirmed' | 'dismissed';

/**
 * One insight node (`app/mindmap_routes.py::_out`). `quote` is the VERBATIM source text the
 * node is grounded on — the asserted fact. `ai_label`/`category` are the model's interpretation
 * of that quote and must always be presented as suggested, not asserted; `clinician_label`, once
 * set, is the clinician's own words and takes precedence for display.
 */
export interface MindmapNode {
	id: string;
	category: string;
	ai_label: string;
	clinician_label: string | null;
	state: MindmapNodeState;
	/** Slice 5d: node authorship tier. 'ai' (default) = model-suggested; 'clinician' = written by
	 * the therapist (a manual node — no quote, highest trust). Drives the "Your note" rendering. */
	origin?: string;
	quote: string;
	verification_stage: string;
	/** Therapist-arranged graph position, normalized [0,1] (Slice 3). Null/undefined => never
	 * arranged => the client uses the computed layout. The API always sends them (may be null). */
	pos_x?: number | null;
	pos_y?: number | null;
	/** Cross-session attribution (Slice 4a). The API always sends these; the source session and its
	 * date, so the aggregate map can show "from session <date>". */
	source_activity_id?: string;
	session_date?: string | null;
	/** Slice 4b: how many DISTINCT sessions ground this node (>=1). >1 => reinforced across sessions
	 * (the "supported by N sessions" weight). `groundings` lists each session's verbatim quote. */
	session_count?: number;
	groundings?: { quote: string; session_date: string | null; verification_stage: string }[];
	/** Slice: why the quote is gone — populated ONLY when an AI-suggested node has no surviving
	 * grounding quote (`app/mindmap_routes.py::_out`). Undefined/null for a clinician-authored node
	 * (it never had one) and for a node whose quote survives. See `absenceCopy` in
	 * `$lib/mindmap/absence` for the render policy — deliberately names no act or date. */
	source_absence?: SourceAbsence | null;
}

export interface MindmapNodePatchInput {
	state?: MindmapNodeState;
	clinician_label?: string;
	category?: string;
}

/** `POST /activities/{id}/mindmap` — re-runs extraction against the activity's capture text.
 * Never duplicates or resets a node the clinician already curated (dedupe is server-side, keyed
 * on category+quote); returns the activity's full current node list, including any preserved
 * curation from a prior run, plus `provenance` (what actually ran — local unless `model` names
 * a cloud model; see `readProvenanceValue`). No `model` -> no `?model=` param -> byte-identical
 * local call, no egress. */
export function generateMindmap(
	activityId: string,
	model?: string
): Promise<{ nodes: MindmapNode[]; provenance: unknown }> {
	const q = model ? `?model=${encodeURIComponent(model)}` : '';
	return httpJson(`/api/activities/${activityId}/mindmap${q}`, { method: 'POST' });
}

/** `GET /activities/{id}/mindmap` — ALL states, including `dismissed`. Callers that render a
 * list must filter `dismissed` out themselves (see `Mindmap.svelte`); this wrapper stays a
 * faithful passthrough of what the API actually returned. */
export function getMindmap(activityId: string): Promise<MindmapNode[]> {
	return httpJson<MindmapNode[]>(`/api/activities/${activityId}/mindmap`);
}

/** `PATCH /mindmap/nodes/{id}` — confirm/dismiss, edit the clinician's own label, or move the
 * node to a different category. Returns the updated node. */
export function patchMindmapNode(nodeId: string, patch: MindmapNodePatchInput): Promise<MindmapNode> {
	return httpJson<MindmapNode>(`/api/mindmap/nodes/${nodeId}`, {
		method: 'PATCH',
		body: JSON.stringify(patch)
	});
}

/** DELETE /mindmap/nodes/{id} — hard-delete a node (cascades its quotes + connections). Permanent,
 * distinct from dismiss (soft/remembered). 204 No Content -> httpVoid (never parses a body). */
export function deleteMindmapNode(nodeId: string): Promise<void> {
	return httpVoid(`/api/mindmap/nodes/${nodeId}`, { method: 'DELETE' });
}

/** POST /clients/{id}/mindmap/nodes — add a clinician-authored node (no quote; highest-trust tier). */
export function addManualNode(
	clientId: string,
	body: { category: string; label: string }
): Promise<MindmapNode> {
	return httpJson<MindmapNode>(`/api/clients/${clientId}/mindmap/nodes`, {
		method: 'POST',
		body: JSON.stringify(body)
	});
}

export type MindmapConnectionState = 'suggested' | 'confirmed' | 'rejected';

/** One connection (`app/mindmap_routes.py::_conn_out`). Undirected: `from`/`to` are canonicalized
 * server-side. `ai_reasoning` is the model's INTERPRETATION of why the two nodes relate — always
 * presented as suggested/tentative until the clinician confirms; never asserted. */
export interface MindmapConnection {
	id: string;
	from_node_id: string;
	to_node_id: string;
	from_label: string;
	to_label: string;
	ai_reasoning: string;
	ai_suggested: boolean;
	state: MindmapConnectionState;
}

/** `GET /activities/{id}/mindmap/connections` — suggested + confirmed only (rejected + dismissed-
 * endpoint connections are filtered server-side). */
export function getConnections(activityId: string): Promise<MindmapConnection[]> {
	return httpJson<MindmapConnection[]>(`/api/activities/${activityId}/mindmap/connections`);
}

/** `POST /activities/{id}/mindmap/connections` — runs suggestion over the session's non-dismissed
 * nodes; never re-proposes a pair already present in any state (incl. reversed). */
export function suggestConnections(activityId: string): Promise<MindmapConnection[]> {
	return httpJson<MindmapConnection[]>(`/api/activities/${activityId}/mindmap/connections`, {
		method: 'POST'
	});
}

/** POST /clients/{id}/mindmap/connections/manual — draw a clinician-authored connection. */
export function addManualConnection(
	clientId: string,
	body: { from_node_id: string; to_node_id: string }
): Promise<MindmapConnection> {
	return httpJson<MindmapConnection>(`/api/clients/${clientId}/mindmap/connections/manual`, {
		method: 'POST',
		body: JSON.stringify(body)
	});
}

/** `PATCH /mindmap/connections/{id}` — confirm (established) or reject (remembered). */
export function patchConnection(
	connectionId: string,
	state: 'confirmed' | 'rejected'
): Promise<MindmapConnection> {
	return httpJson<MindmapConnection>(`/api/mindmap/connections/${connectionId}`, {
		method: 'PATCH',
		body: JSON.stringify({ state })
	});
}

/** `PATCH /mindmap/nodes/{id}` with ONLY the position fields — kept separate from
 * `patchMindmapNode` so a drag-save can never accidentally carry state/label/category. */
export function saveNodePosition(nodeId: string, x: number, y: number): Promise<MindmapNode> {
	return httpJson<MindmapNode>(`/api/mindmap/nodes/${nodeId}`, {
		method: 'PATCH',
		body: JSON.stringify({ pos_x: x, pos_y: y })
	});
}

/** `POST /activities/{id}/mindmap/reset-layout` — clear all arranged positions; the graph falls
 * back to the computed layout. Returns the activity's node list. */
export function resetLayout(activityId: string): Promise<MindmapNode[]> {
	return httpJson<MindmapNode[]>(`/api/activities/${activityId}/mindmap/reset-layout`, {
		method: 'POST'
	});
}

/** `GET /clients/{id}/mindmap` — every non-dismissed node across ALL the client's sessions. */
export function getClientMindmap(clientId: string): Promise<MindmapNode[]> {
	return httpJson<MindmapNode[]>(`/api/clients/${clientId}/mindmap`);
}
/** `GET /clients/{id}/mindmap/connections` — the client's connections (suggested + confirmed). */
export function getClientConnections(clientId: string): Promise<MindmapConnection[]> {
	return httpJson<MindmapConnection[]>(`/api/clients/${clientId}/mindmap/connections`);
}
/** `POST /clients/{id}/mindmap/connections` — suggest links over the client's FULL node set
 * (cross-session); never re-proposes a pair already present in any state (client-wide). */
export function suggestClientConnections(clientId: string): Promise<MindmapConnection[]> {
	return httpJson<MindmapConnection[]>(`/api/clients/${clientId}/mindmap/connections`, { method: 'POST' });
}
/** `POST /clients/{id}/mindmap/reset-layout` — clear all the client's node positions. */
export function resetClientLayout(clientId: string): Promise<MindmapNode[]> {
	return httpJson<MindmapNode[]>(`/api/clients/${clientId}/mindmap/reset-layout`, { method: 'POST' });
}

export type MindmapReinforcementState = 'suggested' | 'confirmed' | 'rejected';

/** One reinforcement (`app/mindmap_routes.py::_reinf_out`). The `quote` is a VERBATIM span from the
 * source session (grounded fact); `ai_reasoning` is the model's INTERPRETATION that it reinforces the
 * target node — suggested/tentative until the clinician confirms. Confirming adds the quote as a new
 * grounding on the target (never rewrites it); rejecting is remembered. */
export interface MindmapReinforcement {
	id: string;
	target_node_id: string;
	target_label: string;
	category: string;
	quote: string;
	ai_reasoning: string;
	verification_stage: string;
	session_date: string | null;
	state: MindmapReinforcementState;
}

/** `GET /clients/{id}/mindmap/reinforcements` — suggested reinforcements awaiting a clinician glance. */
export function getClientReinforcements(clientId: string): Promise<MindmapReinforcement[]> {
	return httpJson<MindmapReinforcement[]>(`/api/clients/${clientId}/mindmap/reinforcements`);
}

/** `PATCH /mindmap/reinforcements/{id}` — confirm (writes a grounding on the target) or reject (remembered). */
export function patchReinforcement(
	reinforcementId: string,
	state: 'confirmed' | 'rejected'
): Promise<MindmapReinforcement> {
	return httpJson<MindmapReinforcement>(`/api/mindmap/reinforcements/${reinforcementId}`, {
		method: 'PATCH',
		body: JSON.stringify({ state })
	});
}
