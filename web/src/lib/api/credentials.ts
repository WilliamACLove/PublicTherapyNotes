// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { httpJson } from './http';

/** Store a clinician-entered cloud provider key (write-only; the key is never read back). */
export function setCredential(provider: string, key: string): Promise<{ status: string }> {
	return httpJson('/api/credentials', { method: 'POST', body: JSON.stringify({ provider, key }) });
}

/** Clear a stored key (falls back to the deployment key, or unavailable). */
export function clearCredential(provider: string): Promise<{ status: string }> {
	return httpJson(`/api/credentials/${encodeURIComponent(provider)}`, { method: 'DELETE' });
}
