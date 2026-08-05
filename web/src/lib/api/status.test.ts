// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test, vi, afterEach } from 'vitest';
import { getStatus } from './status';

afterEach(() => vi.unstubAllGlobals());

test('maps phi_encryption_at_rest → phiEncryptionAtRest', async () => {
	vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
		new Response(JSON.stringify({ phi_encryption_at_rest: true }), { status: 200 })
	));
	expect(await getStatus()).toEqual({ phiEncryptionAtRest: true });
});

test('fail-safe: any error resolves to phiEncryptionAtRest=false (never assert encryption we can’t confirm)', async () => {
	vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 500 })));
	expect(await getStatus()).toEqual({ phiEncryptionAtRest: false });
});
