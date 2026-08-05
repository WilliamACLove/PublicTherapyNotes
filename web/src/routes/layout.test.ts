// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test, vi } from 'vitest';
import { load } from './+layout';

function run(pathname: string, ok: boolean, user: unknown = null) {
	const fetch = vi.fn().mockResolvedValue({ ok, json: async () => user });
	// The real LayoutLoad receives more props; load() only reads fetch + url.
	const promise = load({ fetch, url: new URL(`http://localhost${pathname}`) } as never);
	return { fetch, promise };
}

test('/about is public — no auth fetch, no redirect', async () => {
	const { fetch, promise } = run('/about', false);
	await expect(promise).resolves.toEqual({});
	expect(fetch).not.toHaveBeenCalled();
});

test('/login is public — no auth fetch, no redirect', async () => {
	const { fetch, promise } = run('/login', false);
	await expect(promise).resolves.toEqual({});
	expect(fetch).not.toHaveBeenCalled();
});

test('unauthenticated / still redirects to /login (no auth hole)', async () => {
	const { promise } = run('/', false);
	await expect(promise).rejects.toMatchObject({ status: 303, location: '/login' });
});

test('unauthenticated /settings still redirects to /login', async () => {
	const { promise } = run('/settings', false);
	await expect(promise).rejects.toMatchObject({ status: 303, location: '/login' });
});

test('authenticated / returns the user', async () => {
	const { promise } = run('/', true, { username: 'kevin' });
	await expect(promise).resolves.toEqual({ user: { username: 'kevin' } });
});
