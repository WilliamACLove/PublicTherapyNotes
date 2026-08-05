// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { describe, it, expect, vi, afterEach } from 'vitest';
import { setCredential, clearCredential } from './credentials';

afterEach(() => vi.unstubAllGlobals());

describe('credentials client', () => {
	it('POSTs {provider, key} to /api/credentials', async () => {
		const fetchMock = vi.fn(
			async (_path: string, _init: RequestInit) => new Response(JSON.stringify({ status: 'set' }), { status: 200 })
		);
		vi.stubGlobal('fetch', fetchMock);
		await setCredential('anthropic', 'sk-byok');
		const [path, init] = fetchMock.mock.calls[0];
		expect(path).toBe('/api/credentials');
		expect(init.method).toBe('POST');
		expect(JSON.parse(init.body as string)).toEqual({ provider: 'anthropic', key: 'sk-byok' });
	});

	it('DELETEs to /api/credentials/{provider}', async () => {
		const fetchMock = vi.fn(
			async (_path: string, _init: RequestInit) => new Response(JSON.stringify({ status: 'cleared' }), { status: 200 })
		);
		vi.stubGlobal('fetch', fetchMock);
		await clearCredential('anthropic');
		const [path, init] = fetchMock.mock.calls[0];
		expect(path).toBe('/api/credentials/anthropic');
		expect(init.method).toBe('DELETE');
	});
});
