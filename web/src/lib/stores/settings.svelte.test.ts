// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Pane-collapse persistence. Lives in a `.svelte.test.ts` file because the repo's
 *  vitest config runs those in the jsdom project — plain `*.test.ts` runs in node,
 *  where `localStorage` is undefined and the store's own guard makes persist() a
 *  no-op (so these assertions would be vacuous there, not just failing). */

import { beforeEach, expect, test } from 'vitest';
import { settings, SettingsStore } from './settings.svelte';

beforeEach(() => {
	localStorage.clear();
	settings.setClientPaneOpen(true);
	settings.setProfilePaneOpen(true);
});

// --- side-pane collapse is a persisted preference -------------------------------------------

const STORAGE_KEY = 'tn.settings.v1';

function storedPayload(): Record<string, unknown> {
	return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}');
}

test('collapsing a pane is written to localStorage, so it survives a reload', () => {
	settings.setProfilePaneOpen(false);
	expect(settings.profilePaneOpen).toBe(false);
	expect(storedPayload().profilePaneOpen).toBe(false);

	settings.setClientPaneOpen(false);
	expect(settings.clientPaneOpen).toBe(false);
	expect(storedPayload().clientPaneOpen).toBe(false);

	// ...and reopening is persisted too (not a one-way write).
	settings.setProfilePaneOpen(true);
	expect(storedPayload().profilePaneOpen).toBe(true);
	expect(storedPayload().clientPaneOpen).toBe(false); // the other pane is untouched
});

test('persisting pane state does not clobber the other saved settings', () => {
	settings.setDefaultFormat('SOAP');
	settings.setProfilePaneOpen(false);
	const payload = storedPayload();
	expect(payload.defaultFormat).toBe('SOAP');
	expect(payload.defaultModel).toBe(settings.defaultModel);
	expect(payload.profilePaneOpen).toBe(false);
});

test('a saved payload written before pane state existed still opens both panes', () => {
	// An existing user's localStorage has no pane keys. Defaulting them to closed would
	// hide the per-client retention controls from exactly the people already using the app.
	localStorage.setItem(
		STORAGE_KEY,
		JSON.stringify({ defaultFormat: 'PIRP', defaultModel: 'gemma4:12b-mlx', simpleMode: false })
	);
	const fresh = new SettingsStore();
	expect(fresh.clientPaneOpen).toBe(true);
	expect(fresh.profilePaneOpen).toBe(true);
});

test('a saved payload WITH pane state is honored on load', () => {
	localStorage.setItem(
		STORAGE_KEY,
		JSON.stringify({
			defaultFormat: 'PIRP',
			defaultModel: 'gemma4:12b-mlx',
			simpleMode: false,
			clientPaneOpen: true,
			profilePaneOpen: false
		})
	);
	const fresh = new SettingsStore();
	expect(fresh.profilePaneOpen).toBe(false);
	expect(fresh.clientPaneOpen).toBe(true);
});
