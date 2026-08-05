// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { describe, it, expect, vi, afterEach } from 'vitest';
import { getRetentionDefaults, setRetentionDefaults } from './retention';

afterEach(() => vi.unstubAllGlobals());

describe('retention client', () => {
	it('GETs /api/retention and returns the parsed body', async () => {
		const fetchMock = vi.fn(
			async (_path: string, _init?: RequestInit) =>
				new Response(
					JSON.stringify({ retain_therapist_source: true, retain_transcript: false }),
					{ status: 200 }
				)
		);
		vi.stubGlobal('fetch', fetchMock);
		const result = await getRetentionDefaults();
		const [path, init] = fetchMock.mock.calls[0];
		expect(path).toBe('/api/retention');
		expect(init?.method).toBeUndefined(); // default GET, no method override
		expect(result).toEqual({ retain_therapist_source: true, retain_transcript: false });
	});

	it('PUTs a partial patch as the JSON body to /api/retention', async () => {
		const fetchMock = vi.fn(
			async (_path: string, _init: RequestInit) =>
				new Response(
					JSON.stringify({ retain_therapist_source: false, retain_transcript: false }),
					{ status: 200 }
				)
		);
		vi.stubGlobal('fetch', fetchMock);
		await setRetentionDefaults({ retain_therapist_source: false });
		const [path, init] = fetchMock.mock.calls[0];
		expect(path).toBe('/api/retention');
		expect(init.method).toBe('PUT');
		expect(JSON.parse(init.body as string)).toEqual({ retain_therapist_source: false });
	});
});
