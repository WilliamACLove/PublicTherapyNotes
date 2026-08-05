// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Typed wrappers for `/v1/clients` (see `services/api/app/clients.py` + `schemas.py`). */

import { httpJson, httpVoid } from './http';

/** The 15 optional clinical-profile fields, plus the required `identifier`. */
export interface ClientProfileFields {
	identifier: string;
	name: string;
	gender: string;
	date_of_birth: string | null;
	start_of_care: string | null;
	presenting_concerns: string;
	relevant_history: string;
	presenting_symptoms: string;
	insurance_diagnosis: string;
	strengths: string;
	obstacles: string;
	long_term_goals: string;
	short_term_goals: string;
	cultural_factors: string;
	risk_assessment: string;
	additional_notes: string;
}

export interface Client extends ClientProfileFields {
	id: string;
	created_at: string;
	updated_at: string;
	/** Mindmap Slice 5b — the category framework preset the local model suggests from for this
	 * client ('narrative5' | 'cbt'). Config only, not PHI; see `$lib/api/mindmap`::MINDMAP_FRAMEWORKS. */
	mindmap_framework?: string;
	/** Session-source retention overrides. `null` = inherit the workspace default. */
	retain_therapist_source?: boolean | null;
	retain_transcript?: boolean | null;
	/** Retention slice 2 — set when the client has been archived (hidden from the working
	 * list; destroys nothing). `null` = active. */
	archived_at: string | null;
}

/** Only `identifier` is required on create; every other field defaults server-side. */
export type ClientCreateInput = Pick<ClientProfileFields, 'identifier'> &
	Partial<Omit<ClientProfileFields, 'identifier'>>;

/** A partial profile patch — only the provided fields are updated (`exclude_unset` server-side). */
export type ClientProfilePatch = Partial<ClientProfileFields>;

/** `includeArchived` backs the client list's "Show archived" affordance — the default (false)
 * matches `owned_clients_stmt`'s default, hiding archived clients from the working list. */
export function listClients(includeArchived = false): Promise<Client[]> {
	return httpJson<Client[]>(
		includeArchived ? '/api/clients?include_archived=true' : '/api/clients'
	);
}

export function createClient(payload: ClientCreateInput): Promise<Client> {
	return httpJson<Client>('/api/clients', { method: 'POST', body: JSON.stringify(payload) });
}

export function getClient(id: string): Promise<Client> {
	return httpJson<Client>(`/api/clients/${id}`);
}

export function updateClient(id: string, patch: ClientProfilePatch): Promise<Client> {
	return httpJson<Client>(`/api/clients/${id}`, { method: 'PUT', body: JSON.stringify(patch) });
}

/** A per-client retention override. An explicit `null` means "inherit the workspace default";
 * an omitted field is left unchanged (`exclude_unset` server-side). */
export interface ClientRetentionPatch {
	retain_therapist_source?: boolean | null;
	retain_transcript?: boolean | null;
}

export function setClientRetention(id: string, patch: ClientRetentionPatch): Promise<Client> {
	return httpJson<Client>(`/api/clients/${id}/retention`, {
		method: 'PUT',
		body: JSON.stringify(patch)
	});
}

export interface SourceCount {
	kept: number;
	total: number;
}

export interface ClientSourceSummary {
	/** Counts over SIGNED and AMENDED notes; drafts are excluded (their source is still in use). */
	therapist_source: SourceCount;
	transcript: SourceCount;
}

/** What this client's completed notes still hold, computed server-side — never assembled from
 * counts already in the browser (see `services/api/app/retention.py::client_source_summary`). */
export function getSourceSummary(clientId: string): Promise<ClientSourceSummary> {
	return httpJson<ClientSourceSummary>(`/api/clients/${clientId}/source-summary`);
}

/** The one sanctioned retroactive destruction (parent design §6): destroys one source kind
 * across every signed/amended note for this client, including notes signed under a different
 * retention setting than the one in force now. The signed notes themselves are untouched. */
export function deleteClientSource(
	clientId: string,
	kind: 'therapist_source' | 'transcript'
): Promise<void> {
	return httpVoid(`/api/clients/${clientId}/source/${kind}`, { method: 'DELETE' });
}

/** Hides this client from the working list. Destroys nothing — every signed note stays intact
 * and retrievable, and retained session material stays retained. */
export function archiveClient(clientId: string): Promise<Client> {
	return httpJson<Client>(`/api/clients/${clientId}/archive`, { method: 'POST' });
}

export function unarchiveClient(clientId: string): Promise<Client> {
	return httpJson<Client>(`/api/clients/${clientId}/unarchive`, { method: 'POST' });
}
