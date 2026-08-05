// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { httpJson } from './http';

/** Live deployment-capability flags for the privacy docs (booleans only, no secrets). */
export interface DeploymentStatus {
	phiEncryptionAtRest: boolean;
}

/**
 * GET the deployment status. Fail-safe: any error (offline, non-2xx, malformed)
 * resolves to `phiEncryptionAtRest: false` — the docs must never assert encryption
 * we cannot confirm (honesty: no false green).
 */
export async function getStatus(): Promise<DeploymentStatus> {
	return httpJson<{ phi_encryption_at_rest?: boolean }>('/api/status')
		.then((r) => ({ phiEncryptionAtRest: r.phi_encryption_at_rest === true }))
		.catch(() => ({ phiEncryptionAtRest: false }));
}
