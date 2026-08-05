// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { httpJson } from './http';

export interface ModelEntry {
	id: string;
	size?: number;
	display_name?: string;
}

export interface ProviderModels {
	provider: string;
	tier: number;
	available: boolean;
	key_source?: string;
	models: ModelEntry[];
}

export interface ModelCatalog {
	providers: ProviderModels[];
	credentialPersistence: boolean;
}

/** GET the discovered model catalog + the credential-persistence capability flag. */
export function fetchModels(): Promise<ModelCatalog> {
	return httpJson<{ providers?: ProviderModels[]; credential_persistence?: boolean }>('/api/models').then(
		(r) => ({ providers: r.providers ?? [], credentialPersistence: r.credential_persistence ?? false })
	);
}

/** The picker label for a model: the provider's display_name when it has one
 *  (Anthropic), else the id with a trailing cloud suffix stripped (Ollama). */
export function modelLabel(entry: ModelEntry): string {
	return entry.display_name ?? entry.id.replace(/[:-]cloud$/i, '');
}

/** The honest per-provider chip label. The byok wording depends on whether keys persist. */
export function keySourceLabel(source: string, persistent: boolean): string {
	if (source === 'byok') {
		return persistent ? 'Using your key (saved to your account)' : 'Using your key (this session)';
	}
	if (source === 'deployment') return 'Using the built-in deployment key';
	return 'No key configured';
}

/** Human labels for the discovered providers. Web-side only — the api boundary
 *  names no provider (test_boundary.py). Shared by the Settings picker, the
 *  per-note ModelPicker, and the TrustReceipt egress line. */
export const PROVIDER_LABELS: Record<string, string> = {
	// Custody, not location (see web/src/lib/custody-framing.test.ts): the local model runs on
	// whatever equipment hosts the stack, which on a LAN or appliance deployment is the server,
	// not the machine holding the browser. Matches the gateway's own Tier-1 label.
	local: 'Equipment you control',
	ollama_cloud: 'Ollama Cloud',
	anthropic: 'Claude',
	// The `modelGroupsForDisplay` fallback sentinel (settings.svelte.ts) when the saved
	// model isn't in the discovered catalog — keeps Settings' group header meaningful.
	// Kept identical to ModelPicker's own 'current' optgroup label (below) so the rare
	// fallback path reads consistently with the per-note picker.
	current: 'Current model'
};

export function providerLabel(provider: string): string {
	return PROVIDER_LABELS[provider] ?? provider;
}

/** Cloud-bound model id. KEEP IN SYNC with services/api/app/generation/targets.py
 * (is_cloud_model): claude-* or a :cloud/-cloud suffix tag. Used to pin recorded-session
 * notes to local models in the UI (the server refuses cloud regardless — this is UX, not
 * the enforcement point). */
export function isCloudModelId(id: string): boolean {
	return id.startsWith('claude-') || id.endsWith(':cloud') || id.endsWith('-cloud');
}
