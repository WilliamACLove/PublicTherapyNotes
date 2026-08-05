// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * Workspace-level defaults, persisted to `localStorage` (M1a choice, avoids a
 * `workspace_settings` schema migration for a single-clinician local install —
 * see `docs/HONEST-STATE.md`). Unlike `ui.svelte.ts`'s per-client working
 * state, these values are deliberately global and *survive* client switches
 * and reloads: they seed the next capture, they aren't cleared by FR-CM-4
 * isolation.
 *
 * `simpleMode` itself still lives on the `ui` store (Shell and friends
 * already read it from there) — this store is just responsible for loading
 * its persisted value into `ui` once at startup and writing it back out
 * whenever the Settings page changes it, so there's a single reactive
 * source of truth (`ui.simpleMode`) rather than two copies drifting apart.
 */

import { NOTE_FORMATS, type NoteFormat } from '$lib/api/activities';
import { fetchModels, isCloudModelId, type ProviderModels } from '$lib/api/models';
import { ui } from './ui.svelte';

const STORAGE_KEY = 'tn.settings.v1';

const DEFAULT_FORMAT: NoteFormat = 'PIRP';
const DEFAULT_MODEL = 'gemma4:12b-mlx';

interface PersistedSettings {
	defaultFormat: NoteFormat;
	defaultModel: string;
	simpleMode: boolean;
	/** Side-pane collapse state. Persisted so collapsing a pane is a lasting choice
	 *  rather than one the next reload undoes — the profile pane in particular hosts
	 *  the per-client session-material controls. Browser-local (a layout preference),
	 *  unlike the retention settings themselves, which are server-side because they
	 *  govern what `sign()` destroys. */
	clientPaneOpen: boolean;
	profilePaneOpen: boolean;
}

function isNoteFormat(value: unknown): value is NoteFormat {
	return typeof value === 'string' && (NOTE_FORMATS as readonly string[]).includes(value);
}

function load(): PersistedSettings {
	const fallback: PersistedSettings = {
		defaultFormat: DEFAULT_FORMAT,
		defaultModel: DEFAULT_MODEL,
		simpleMode: false,
		clientPaneOpen: true,
		profilePaneOpen: true
	};
	if (typeof localStorage === 'undefined') return fallback;
	try {
		const raw = localStorage.getItem(STORAGE_KEY);
		if (!raw) return fallback;
		const parsed = JSON.parse(raw) as Partial<PersistedSettings>;
		return {
			defaultFormat: isNoteFormat(parsed.defaultFormat) ? parsed.defaultFormat : fallback.defaultFormat,
			defaultModel:
				typeof parsed.defaultModel === 'string' && parsed.defaultModel.trim()
					? parsed.defaultModel
					: fallback.defaultModel,
			simpleMode: typeof parsed.simpleMode === 'boolean' ? parsed.simpleMode : fallback.simpleMode,
			// Absent on payloads written before pane state was persisted — fall back to open.
			clientPaneOpen:
				typeof parsed.clientPaneOpen === 'boolean' ? parsed.clientPaneOpen : fallback.clientPaneOpen,
			profilePaneOpen:
				typeof parsed.profilePaneOpen === 'boolean'
					? parsed.profilePaneOpen
					: fallback.profilePaneOpen
		};
	} catch {
		// Corrupt or foreign localStorage value — fall back to defaults rather than throw.
		return fallback;
	}
}

/** Exported for tests only: the app uses the `settings` singleton below. A fresh
 *  instance is the only way to exercise the constructor's localStorage load path,
 *  which is what guarantees an existing user's saved payload still opens the panes. */
export class SettingsStore {
	defaultFormat = $state<NoteFormat>(DEFAULT_FORMAT);
	defaultModel = $state<string>(DEFAULT_MODEL);
	discovered = $state<ProviderModels[]>([]);
	modelsLoaded = $state(false);
	credentialPersistence = $state(false);
	clientPaneOpen = $state(true);
	profilePaneOpen = $state(true);

	constructor() {
		const loaded = load();
		this.defaultFormat = loaded.defaultFormat;
		this.defaultModel = loaded.defaultModel;
		this.clientPaneOpen = loaded.clientPaneOpen;
		this.profilePaneOpen = loaded.profilePaneOpen;
		ui.setSimpleMode(loaded.simpleMode);
	}

	private persist(): void {
		if (typeof localStorage === 'undefined') return;
		const payload: PersistedSettings = {
			defaultFormat: this.defaultFormat,
			defaultModel: this.defaultModel,
			simpleMode: ui.simpleMode,
			clientPaneOpen: this.clientPaneOpen,
			profilePaneOpen: this.profilePaneOpen
		};
		localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
	}

	setDefaultFormat(format: NoteFormat): void {
		this.defaultFormat = format;
		this.persist();
	}

	setDefaultModel(model: string): void {
		this.defaultModel = model;
		this.persist();
	}

	/** Routed through here (rather than `ui.setSimpleMode` directly) so the Settings page's choice is remembered across reloads. */
	setSimpleMode(value: boolean): void {
		ui.setSimpleMode(value);
		this.persist();
	}

	setClientPaneOpen(value: boolean): void {
		this.clientPaneOpen = value;
		this.persist();
	}

	setProfilePaneOpen(value: boolean): void {
		this.profilePaneOpen = value;
		this.persist();
	}

	async refreshModels(): Promise<void> {
		try {
			const cat = await fetchModels();
			this.discovered = cat.providers;
			this.credentialPersistence = cat.credentialPersistence;
		} catch {
			this.discovered = []; // fail-soft: the fallback below keeps generation working
		}
		this.modelsLoaded = true;
	}

	/** Discovered groups, guaranteed to include the current defaultModel so it stays selectable
	 *  even if discovery is empty or the saved model isn't in the catalog (fail-soft). */
	get modelGroupsForDisplay(): ProviderModels[] {
		const groups = this.discovered;
		const present = groups.some((g) => g.models.some((m) => m.id === this.defaultModel));
		if (present) return groups;
		const fallback: ProviderModels = {
			provider: 'current',
			tier: 1,
			available: true,
			models: [{ id: this.defaultModel, size: 0 }]
		};
		return [fallback, ...groups];
	}

	/** The id of a model that runs on the user's OWN equipment: the first non-cloud model in a
	 *  discovered `local` provider group, else the hardcoded local `DEFAULT_MODEL`. NEVER returns
	 *  a cloud id — used to pin recorded-session notes local even when `defaultModel` is a cloud
	 *  model (NFR-SEC-1). The `isCloudModelId` filter is belt-and-braces against a mis-tagged
	 *  catalog entry. */
	firstLocalModel(): string {
		const local = this.discovered.find((g) => g.provider === 'local');
		const first = local?.models.find((m) => !isCloudModelId(m.id))?.id;
		return first ?? DEFAULT_MODEL;
	}
}

export const settings = new SettingsStore();
