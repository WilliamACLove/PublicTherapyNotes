// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { httpJson } from './http';

/** M2b-1 consent (FR-CAP-7): the server records the THERAPIST'S attestation of client
 * consent — method + template version + timestamp. Never presented as a client signature. */
export type ConsentMethod = 'verbal' | 'written_on_file';

export interface ConsentStatus {
	active: boolean;
	method?: string | null;
	template_version?: string | null;
	attested_at?: string | null;
}

export function getConsent(clientId: string): Promise<ConsentStatus> {
	return httpJson<ConsentStatus>(`/api/clients/${clientId}/consent`);
}

export function attestConsent(clientId: string, method: ConsentMethod): Promise<ConsentStatus> {
	return httpJson<ConsentStatus>(`/api/clients/${clientId}/consent`, {
		method: 'POST',
		body: JSON.stringify({ method })
	});
}

export function revokeConsent(clientId: string): Promise<ConsentStatus> {
	return httpJson<ConsentStatus>(`/api/clients/${clientId}/consent/revoke`, { method: 'POST' });
}
