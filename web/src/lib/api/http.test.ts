// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { afterEach, describe, expect, it, test, vi } from 'vitest';
import { ApiError, httpJson, httpNdjsonStream, type GenEvent } from './http';

/** Builds a `Response` whose body streams the given byte chunks one `read()` at a time. */
function streamOf(chunks: string[]): Response {
	const encoder = new TextEncoder();
	const stream = new ReadableStream<Uint8Array>({
		start(controller) {
			for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
			controller.close();
		}
	});
	return new Response(stream, { status: 200, headers: { 'content-type': 'application/x-ndjson' } });
}

async function collect(gen: AsyncGenerator<GenEvent>): Promise<GenEvent[]> {
	const out: GenEvent[] = [];
	for await (const evt of gen) out.push(evt);
	return out;
}

afterEach(() => vi.unstubAllGlobals());
afterEach(() => vi.restoreAllMocks());

describe('httpNdjsonStream', () => {
	it('parses multiple chunk lines then a terminal error line, in order', async () => {
		vi.spyOn(globalThis, 'fetch').mockResolvedValue(
			streamOf([
				'{"type":"chunk","text":"Hello "}\n',
				'{"type":"chunk","text":"world"}\n',
				'{"type":"error","message":"local generation unavailable"}\n'
			])
		);

		const events = await collect(httpNdjsonStream('/api/activities/x/generate', { method: 'POST' }));

		expect(events).toEqual([
			{ type: 'chunk', text: 'Hello ' },
			{ type: 'chunk', text: 'world' },
			{ type: 'error', message: 'local generation unavailable' }
		]);
	});

	it('flushes a final line that has no trailing newline', async () => {
		vi.spyOn(globalThis, 'fetch').mockResolvedValue(
			streamOf(['{"type":"chunk","text":"partial"}\n', '{"type":"chunk","text":"tail, no newline"}'])
		);

		const events = await collect(httpNdjsonStream('/api/activities/x/generate', { method: 'POST' }));

		expect(events).toEqual([
			{ type: 'chunk', text: 'partial' },
			{ type: 'chunk', text: 'tail, no newline' }
		]);
	});

	it('skips blank lines', async () => {
		vi.spyOn(globalThis, 'fetch').mockResolvedValue(
			streamOf(['{"type":"chunk","text":"a"}\n', '\n', '   \n', '{"type":"chunk","text":"b"}\n'])
		);

		const events = await collect(httpNdjsonStream('/api/activities/x/generate', { method: 'POST' }));

		expect(events).toEqual([
			{ type: 'chunk', text: 'a' },
			{ type: 'chunk', text: 'b' }
		]);
	});

	it('reassembles a JSON object split across two reader.read() reads', async () => {
		// The object is cut mid-way through the value, across two separate
		// stream chunks — proving the internal buffer accumulates bytes across
		// `read()` calls rather than trying to parse each one independently.
		vi.spyOn(globalThis, 'fetch').mockResolvedValue(
			streamOf(['{"type":"chunk","te', 'xt":"split across reads"}\n'])
		);

		const events = await collect(httpNdjsonStream('/api/activities/x/generate', { method: 'POST' }));

		expect(events).toEqual([{ type: 'chunk', text: 'split across reads' }]);
	});
});

test('ApiError carries the server detail string and keeps the envelope message', async () => {
	vi.stubGlobal(
		'fetch',
		vi.fn().mockResolvedValue(
			new Response(JSON.stringify({ detail: 'this note is built from a session recording — it stays on equipment you control, so cloud models are unavailable' }), { status: 409 })
		)
	);
	await expect(httpJson('/api/x', { method: 'POST' })).rejects.toMatchObject({
		status: 409,
		detail: 'this note is built from a session recording — it stays on equipment you control, so cloud models are unavailable'
	});
	// message keeps the developer envelope unchanged
	try {
		await httpJson('/api/x', { method: 'POST' });
	} catch (e) {
		expect((e as ApiError).message).toContain('failed (409)');
	}
});

test('ApiError.detail is null when the error body has no detail', async () => {
	vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('nope', { status: 500 })));
	await expect(httpJson('/api/x')).rejects.toMatchObject({ status: 500, detail: null });
});
