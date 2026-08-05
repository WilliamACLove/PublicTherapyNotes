// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * Production browser→api proxy for the packaged (adapter-node) web container.
 *
 * The browser talks to `/api/*`; this forwards to the internal `api` service at
 * `/v1/*`, mirroring the dev-only vite proxy (`vite.config.ts`) so dev and prod
 * behave identically. Under `vite dev`, Vite intercepts `/api` before SvelteKit,
 * so this hook is inert there; in the packaged container it is the only thing
 * that lets the browser reach the backend. The upstream body is streamed through
 * unbuffered so the multi-minute generation response flows incrementally.
 */

import type { Handle } from '@sveltejs/kit';
import { env } from '$env/dynamic/private';

const API_BASE = env.API_INTERNAL_URL ?? 'http://api:8000';
// Headers that must not be forwarded verbatim: connection-scoped, or recomputed
// by fetch for the re-sent body.
const STRIP = new Set(['host', 'connection', 'keep-alive', 'transfer-encoding', 'upgrade', 'content-length']);

export const handle: Handle = async ({ event, resolve }) => {
	const { pathname, search } = event.url;
	if (pathname === '/api' || pathname.startsWith('/api/')) {
		const target = `${API_BASE}${pathname.replace(/^\/api/, '/v1')}${search}`;
		const method = event.request.method;
		const headers = new Headers();
		for (const [k, v] of event.request.headers) {
			if (!STRIP.has(k.toLowerCase())) headers.set(k, v);
		}
		const hasBody = method !== 'GET' && method !== 'HEAD';
		const body = hasBody ? await event.request.arrayBuffer() : undefined;
		let upstream: Response;
		try {
			upstream = await fetch(target, { method, headers, body, redirect: 'manual' });
		} catch {
			return new Response(JSON.stringify({ detail: 'api service unreachable' }), {
				status: 502,
				headers: { 'content-type': 'application/json' }
			});
		}
		// With redirect:'manual', a 3xx upstream is an opaque-redirect response
		// (status 0), and `new Response(body, { status: 0 })` throws (status must be
		// 200–599). No route emits a redirect today, but a load-bearing proxy must not
		// crash on one — surface it as a 502 instead.
		if (upstream.status === 0 || upstream.type === 'opaqueredirect') {
			return new Response(JSON.stringify({ detail: 'unexpected upstream redirect' }), {
				status: 502,
				headers: { 'content-type': 'application/json' }
			});
		}
		// Response-header allowlist: content-type, plus set-cookie so auth (login/logout)
		// can set/clear the session cookie in the browser (multi-user LAN sub-project A).
		const outHeaders = new Headers();
		const ct = upstream.headers.get('content-type');
		if (ct) outHeaders.set('content-type', ct);
		const setCookies =
			upstream.headers.getSetCookie?.() ??
			(upstream.headers.get('set-cookie') ? [upstream.headers.get('set-cookie') as string] : []);
		for (const cookie of setCookies) outHeaders.append('set-cookie', cookie);
		return new Response(upstream.body, {
			status: upstream.status,
			statusText: upstream.statusText,
			headers: outHeaders
		});
	}
	return resolve(event);
};
