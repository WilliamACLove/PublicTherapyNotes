// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { describe, it, expect, vi, afterEach } from 'vitest';
import { handle } from './hooks.server';

function ev(pathname: string, init: { method?: string; body?: string; search?: string } = {}) {
	const url = new URL(`http://localhost:3000${pathname}${init.search ?? ''}`);
	const request = new Request(url, { method: init.method ?? 'GET', body: init.body });
	return { url, request } as unknown as Parameters<typeof handle>[0]['event'];
}

afterEach(() => vi.restoreAllMocks());

describe('hooks.server proxy', () => {
	it('proxies /api/* to the api service /v1/* and returns the upstream status/body', async () => {
		const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
			new Response('[]', { status: 200, headers: { 'content-type': 'application/json' } })
		);
		const res = await handle({ event: ev('/api/clients'), resolve: vi.fn() });
		expect(fetchMock.mock.calls[0][0]).toBe('http://api:8000/v1/clients');
		expect(res.status).toBe(200);
		expect(await res.text()).toBe('[]');
	});

	it('preserves the query string', async () => {
		const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('[]', { status: 200 }));
		await handle({ event: ev('/api/activities', { search: '?client_id=abc' }), resolve: vi.fn() });
		expect(fetchMock.mock.calls[0][0]).toBe('http://api:8000/v1/activities?client_id=abc');
	});

	it('streams the upstream body through without buffering (never consumes it)', async () => {
		const stream = new ReadableStream({
			start(c) { c.enqueue(new TextEncoder().encode('a')); c.close(); }
		});
		const upstream = new Response(stream, { status: 200 });
		const textSpy = vi.spyOn(upstream, 'text');
		const bufSpy = vi.spyOn(upstream, 'arrayBuffer');
		vi.spyOn(globalThis, 'fetch').mockResolvedValue(upstream);
		const res = await handle({ event: ev('/api/activities/x/generate', { method: 'POST' }), resolve: vi.fn() });
		expect(textSpy).not.toHaveBeenCalled();
		expect(bufSpy).not.toHaveBeenCalled();
		expect(res.body).toBeInstanceOf(ReadableStream);
		expect(await res.text()).toBe('a');
	});

	it('returns 502 when the api is unreachable', async () => {
		vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('ECONNREFUSED'));
		const res = await handle({ event: ev('/api/clients'), resolve: vi.fn() });
		expect(res.status).toBe(502);
	});

	it('returns 502 on an opaque upstream redirect (status 0)', async () => {
		// redirect:'manual' yields an opaque-redirect response (status 0) for a 3xx
		// upstream; new Response(body, {status: 0}) would throw, so the hook must guard.
		// Response.status is a read-only getter, so a real status-0 Response can't be
		// constructed here; a minimal stand-in is enough to exercise the guard.
		const opaque = { status: 0, type: 'opaqueredirect', headers: new Headers(), body: null } as unknown as Response;
		vi.spyOn(globalThis, 'fetch').mockResolvedValue(opaque);
		const res = await handle({ event: ev('/api/clients'), resolve: vi.fn() });
		expect(res.status).toBe(502);
	});

	it('passes non-/api requests through to resolve()', async () => {
		const resolve = vi.fn().mockResolvedValue(new Response('page'));
		await handle({ event: ev('/'), resolve });
		expect(resolve).toHaveBeenCalledOnce();
	});
});

describe('proxy Set-Cookie passthrough', () => {
	it('relays an upstream Set-Cookie header to the browser', async () => {
		const upstream = new Response('{}', {
			status: 200,
			headers: { 'content-type': 'application/json', 'set-cookie': 'tn_session=abc; HttpOnly; Path=/' }
		});
		vi.stubGlobal('fetch', vi.fn(async () => upstream));
		const event: any = {
			url: new URL('http://localhost/api/auth/login'),
			request: new Request('http://localhost/api/auth/login', { method: 'POST', body: '{}' })
		};
		const res = await handle({ event, resolve: async () => new Response('x') } as any);
		// undici exposes combined or getSetCookie(); assert the cookie is present either way.
		const sc = res.headers.getSetCookie?.() ?? [res.headers.get('set-cookie')].filter(Boolean);
		expect(sc.join(';')).toContain('tn_session=abc');
		vi.unstubAllGlobals();
	});
});
