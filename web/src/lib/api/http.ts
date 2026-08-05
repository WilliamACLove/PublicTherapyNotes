// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * Small shared fetch helpers for `$lib/api/*`. All requests go through the
 * `/api` dev-server proxy (see `vite.config.ts`), which forwards to the api
 * service — never directly to a remote host. Nothing here ever leaves the
 * machine.
 */

export class ApiError extends Error {
	readonly status: number;
	readonly detail: string | null;

	constructor(status: number, message: string, detail: string | null = null) {
		super(message);
		this.name = 'ApiError';
		this.status = status;
		this.detail = detail;
	}
}

async function request(path: string, init?: RequestInit): Promise<Response> {
	const headers: Record<string, string> = {};
	if (init?.body !== undefined) headers['content-type'] = 'application/json';
	const res = await fetch(path, { ...init, headers: { ...headers, ...init?.headers } });
	if (!res.ok) {
		let detailSuffix = '';
		let detailValue: string | null = null;
		try {
			const body = await res.json();
			if (body?.detail !== undefined && body?.detail !== null) {
				// The raw human string when the server sent one (FastAPI HTTPException detail is a
				// string here); JSON-encode only for the developer envelope, never for `detail`.
				detailValue = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
				detailSuffix = `: ${JSON.stringify(body.detail)}`;
			}
		} catch {
			// error body wasn't JSON (or was empty) — fall back to the bare status
		}
		throw new ApiError(res.status, `${init?.method ?? 'GET'} ${path} failed (${res.status})${detailSuffix}`, detailValue);
	}
	return res;
}

/** JSON request/response round-trip. */
export async function httpJson<T>(path: string, init?: RequestInit): Promise<T> {
	const res = await request(path, init);
	return (await res.json()) as T;
}

/**
 * Fire-and-forget request for endpoints that respond with no body (e.g. `204 No
 * Content`). Never calls `res.json()` — a successful empty-body response must not throw.
 */
export async function httpVoid(path: string, init?: RequestInit): Promise<void> {
	await request(path, init);
}

export type GenEvent = { type: 'chunk'; text: string } | { type: 'error'; message: string };

/** Reads an application/x-ndjson stream, yielding one parsed JSON object per line. */
export async function* httpNdjsonStream(path: string, init?: RequestInit): AsyncGenerator<GenEvent> {
	const res = await request(path, init);
	if (!res.body) throw new ApiError(res.status, `${path} returned no body`);
	const reader = res.body.getReader();
	const decoder = new TextDecoder();
	let buf = '';
	const flushLines = function* (final: boolean): Generator<GenEvent> {
		let nl: number;
		while ((nl = buf.indexOf('\n')) !== -1) {
			const line = buf.slice(0, nl).trim();
			buf = buf.slice(nl + 1);
			if (line) yield JSON.parse(line) as GenEvent;
		}
		if (final && buf.trim()) {
			yield JSON.parse(buf.trim()) as GenEvent;
			buf = '';
		}
	};
	for (;;) {
		const { value, done } = await reader.read();
		if (done) break;
		buf += decoder.decode(value, { stream: true });
		yield* flushLines(false);
	}
	buf += decoder.decode();
	yield* flushLines(true);
}
