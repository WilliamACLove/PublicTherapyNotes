// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { ApiError } from './http';

/** POST /api/transcribe — send a recorded audio clip to the LOCAL transcription service (via the
 * api) and get the transcript. Multipart (FormData sets its own boundary content-type), so this
 * uses raw fetch, not httpJson. Audio never reaches the cloud — it goes to the local service only. */
export async function transcribeAudio(blob: Blob): Promise<{ text: string }> {
	const fd = new FormData();
	fd.append('audio', blob, 'dictation.webm');
	const res = await fetch('/api/transcribe', { method: 'POST', body: fd });
	if (!res.ok) throw new ApiError(res.status, `transcribe failed (${res.status})`);
	return res.json();
}
