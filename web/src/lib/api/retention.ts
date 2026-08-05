// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Typed wrappers for `/v1/retention` (see `services/api/app/retention_routes.py`).
 *
 * These defaults live on the server, not in `localStorage` like the rest of the settings
 * store: they govern what `sign()` destroys, so a per-browser value would be invisible to
 * the API and silently different on another device.
 */

import { httpJson } from './http';

export interface RetentionDefaults {
	/** Keep the therapist's own typed/dictated capture after sign. Ships true. */
	retain_therapist_source: boolean;
	/** Keep the client's approved transcript after sign. Ships false. */
	retain_transcript: boolean;
}

export type RetentionDefaultsPatch = Partial<RetentionDefaults>;

export function getRetentionDefaults(): Promise<RetentionDefaults> {
	return httpJson<RetentionDefaults>('/api/retention');
}

export function setRetentionDefaults(patch: RetentionDefaultsPatch): Promise<RetentionDefaults> {
	return httpJson<RetentionDefaults>('/api/retention', {
		method: 'PUT',
		body: JSON.stringify(patch)
	});
}
