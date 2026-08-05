// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render } from '@testing-library/svelte';
import { expect, test, beforeEach } from 'vitest';
import ModelPicker from './ModelPicker.svelte';
import { settings } from '$lib/stores/settings.svelte';

beforeEach(() => {
	// Drive the store directly; modelsLoaded=true so the component's onMount doesn't fetch.
	settings.modelsLoaded = true;
	settings.defaultModel = 'gemma4:12b-mlx';
	settings.discovered = [
		{ provider: 'local', tier: 1, available: true, key_source: 'none',
			models: [{ id: 'gemma4:12b-mlx', display_name: 'Gemma 4 12B' }] },
		{ provider: 'anthropic', tier: 4, available: true, key_source: 'byok',
			models: [{ id: 'claude-opus-4-8', display_name: 'Claude Opus 4.8' }] },
		{ provider: 'ollama_cloud', tier: 3, available: false, key_source: 'none',
			models: [{ id: 'gpt-oss:120b-cloud', display_name: 'gpt-oss 120B' }] }
	];
});

test('renders the picker with the discovered groups', () => {
	const { getByTestId } = render(ModelPicker, { props: { value: 'gemma4:12b-mlx' } });
	expect(getByTestId('model-picker')).toBeTruthy();
	expect(getByTestId('model-option-claude-opus-4-8')).toBeTruthy();
});

test('groups are labeled local vs cloud, with a Settings hint on the keyless cloud group', () => {
	const { container } = render(ModelPicker, { props: { value: 'gemma4:12b-mlx' } });
	const labels = Array.from(container.querySelectorAll('optgroup')).map((o) => (o as HTMLOptGroupElement).label);
	// Custody, not location: on a LAN/appliance deployment the local model runs on the server,
	// not on the machine holding the browser, so "On your device" was false on exactly the setup
	// this product is built toward. This test asserted that phrase until 2026-07-31 — a test
	// defending the claim it should have banned.
	expect(labels.some((l) => l === 'Equipment you control')).toBe(true);
	expect(labels.every((l) => !/on (your|this) (device|computer)/i.test(l))).toBe(true);
	expect(labels.some((l) => l.includes('Cloud — anonymized first'))).toBe(true);
	expect(labels.some((l) => l.includes('add a key in Settings'))).toBe(true); // the unavailable ollama_cloud group
});

test('a keyless cloud model is disabled; an available one is not', () => {
	const { getByTestId } = render(ModelPicker, { props: { value: 'gemma4:12b-mlx' } });
	expect((getByTestId('model-option-claude-opus-4-8') as HTMLOptionElement).disabled).toBe(false);
	expect((getByTestId('model-option-gpt-oss:120b-cloud') as HTMLOptionElement).disabled).toBe(true);
});

test('the select reflects the bound value', () => {
	const { getByTestId } = render(ModelPicker, { props: { value: 'claude-opus-4-8' } });
	expect((getByTestId('model-select') as HTMLSelectElement).value).toBe('claude-opus-4-8');
});

test('cloudDisabled disables cloud options with an honest label, local stays enabled', async () => {
	settings.modelsLoaded = true;
	settings.discovered = [
		{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 0 }] },
		{ provider: 'anthropic', tier: 4, available: true, models: [{ id: 'claude-sonnet-5', size: 0 }] }
	];
	const { getByTestId, container } = render(ModelPicker, {
		value: 'gemma4:12b-mlx',
		cloudDisabled: true
	});
	const local = getByTestId('model-option-gemma4:12b-mlx') as HTMLOptionElement;
	const cloud = getByTestId('model-option-claude-sonnet-5') as HTMLOptionElement;
	expect(local.disabled).toBe(false);
	expect(cloud.disabled).toBe(true);
	const groups = Array.from(container.querySelectorAll('optgroup')).map((g) => g.label);
	expect(groups.some((l) => l.includes('unavailable for recorded sessions'))).toBe(true);
});
