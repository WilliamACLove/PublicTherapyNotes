// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test } from 'vitest';
import { settings } from './settings.svelte';
import { isCloudModelId } from '$lib/api/models';

test('firstLocalModel returns the first local group model', () => {
	settings.discovered = [
		{ provider: 'anthropic', tier: 4, available: true, models: [{ id: 'claude-sonnet-5', size: 0 }] },
		{ provider: 'local', tier: 1, available: true, models: [{ id: 'gemma4:12b-mlx', size: 0 }, { id: 'phi4:mini', size: 0 }] }
	];
	expect(settings.firstLocalModel()).toBe('gemma4:12b-mlx');
	expect(isCloudModelId(settings.firstLocalModel())).toBe(false);
});

test('firstLocalModel never returns a cloud id — falls back to a local default when discovery is empty or all-cloud', () => {
	settings.discovered = [];
	expect(isCloudModelId(settings.firstLocalModel())).toBe(false);
	settings.discovered = [
		{ provider: 'anthropic', tier: 4, available: true, models: [{ id: 'claude-sonnet-5', size: 0 }] },
		{ provider: 'ollama_cloud', tier: 3, available: true, models: [{ id: 'glm-5.2:cloud', size: 0 }] }
	];
	expect(isCloudModelId(settings.firstLocalModel())).toBe(false);
});
