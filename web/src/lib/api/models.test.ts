// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { describe, it, expect, vi, afterEach } from 'vitest';
import { fetchModels, modelLabel, keySourceLabel } from './models';

afterEach(() => vi.unstubAllGlobals());

describe('fetchModels', () => {
	it('unwraps the providers array from /api/models', async () => {
		const payload = {
			providers: [
				{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 1 }] },
				{ provider: 'ollama_cloud', tier: 3, available: false, models: [{ id: 'glm-5.2:cloud', size: 0 }] }
			]
		};
		vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(payload), { status: 200 })));
		const cat = await fetchModels();
		expect(cat.providers.map((g) => g.provider)).toEqual(['local', 'ollama_cloud']);
		expect(cat.providers[1].available).toBe(false);
	});

	it('returns providers + credentialPersistence from /api/models', async () => {
		const payload = {
			credential_persistence: true,
			providers: [
				{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 1 }] }
			]
		};
		vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(payload), { status: 200 })));
		const cat = await fetchModels();
		expect(cat.providers.map((g) => g.provider)).toEqual(['local']);
		expect(cat.credentialPersistence).toBe(true);
	});

	it('defaults credentialPersistence to false when absent (fail-soft body)', async () => {
		vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ providers: [] }), { status: 200 })));
		const cat = await fetchModels();
		expect(cat.credentialPersistence).toBe(false);
	});
});

describe('keySourceLabel', () => {
	it('byok reflects persistence', () => {
		// "saved on this device" was false AND self-contradictory: keys are held server-side in
		// the gateway's encrypted store, which the Settings subtitle already says ("provider keys
		// … are saved to your account instead").
		expect(keySourceLabel('byok', true)).toBe('Using your key (saved to your account)');
		expect(keySourceLabel('byok', false)).toBe('Using your key (this session)');
	});
	it('deployment and none are persistence-independent', () => {
		expect(keySourceLabel('deployment', true)).toBe('Using the built-in deployment key');
		expect(keySourceLabel('none', false)).toBe('No key configured');
	});
});

describe('modelLabel', () => {
	it('prefers the API display_name when present', () => {
		expect(modelLabel({ id: 'claude-opus-4-8', display_name: 'Claude Opus 4.8' })).toBe(
			'Claude Opus 4.8'
		);
	});
	it('falls back to the id with the cloud suffix stripped', () => {
		expect(modelLabel({ id: 'glm-5.2:cloud' })).toBe('glm-5.2');
		expect(modelLabel({ id: 'qwen3.5:397b-cloud' })).toBe('qwen3.5:397b');
	});
	it('uses a plain local id unchanged', () => {
		expect(modelLabel({ id: 'gemma4:12b-mlx' })).toBe('gemma4:12b-mlx');
	});
});
