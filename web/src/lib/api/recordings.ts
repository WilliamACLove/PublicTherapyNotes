// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { ApiError, httpJson, httpVoid } from './http';

/** M2b-1 ambient-recording client. Audio goes browser -> api -> local transcription service,
 * NEVER the gateway/cloud. Chunks are encrypted at rest server-side; approve deletes the audio;
 * sign deletes the transcript (the ephemeral session-data lifecycle, spec §4). */
export type RecordingStatus = 'recording' | 'transcribing' | 'ready_for_review' | 'approved' | 'error';

export interface Recording {
	id: string;
	activity_id: string;
	status: RecordingStatus;
	mime_type: string;
	started_at: string;
	finalized_at: string | null;
	error_detail: string | null;
	segment_count: number;
}

export interface Segment {
	id: string;
	seq: number;
	start_ms: number;
	end_ms: number;
	text: string;
	speaker: string | null; // M2b-2 diarization slot — always null today
	edited: boolean;
}

export function createRecording(activityId: string, mimeType: string): Promise<Recording> {
	return httpJson<Recording>(`/api/activities/${activityId}/recording`, {
		method: 'POST',
		body: JSON.stringify({ mime_type: mimeType })
	});
}

/** Multipart like transcribeAudio (FormData sets its own boundary), so raw fetch. */
export async function uploadChunk(recordingId: string, seq: number, blob: Blob): Promise<void> {
	const fd = new FormData();
	fd.append('audio', blob, `chunk-${seq}.webm`);
	const res = await fetch(`/api/recordings/${recordingId}/chunks?seq=${seq}`, {
		method: 'POST',
		body: fd
	});
	if (!res.ok) throw new ApiError(res.status, `chunk upload failed (${res.status})`);
}

export function finalizeRecording(recordingId: string): Promise<Recording> {
	return httpJson<Recording>(`/api/recordings/${recordingId}/finalize`, { method: 'POST' });
}

/** null (not an error) when the activity has no recording. */
export async function getActivityRecording(activityId: string): Promise<Recording | null> {
	try {
		return await httpJson<Recording>(`/api/activities/${activityId}/recording`);
	} catch (err) {
		if (err instanceof ApiError && err.status === 404) return null;
		throw err;
	}
}

/** Recovery probe: the client's newest recording on a draft note, or null. */
export async function getClientPendingRecording(clientId: string): Promise<Recording | null> {
	try {
		return await httpJson<Recording>(`/api/clients/${clientId}/recording`);
	} catch (err) {
		if (err instanceof ApiError && err.status === 404) return null;
		throw err;
	}
}

export function getSegments(recordingId: string): Promise<Segment[]> {
	return httpJson<Segment[]>(`/api/recordings/${recordingId}/segments`);
}

export function patchSegment(segmentId: string, text: string): Promise<Segment> {
	return httpJson<Segment>(`/api/segments/${segmentId}`, {
		method: 'PATCH',
		body: JSON.stringify({ text })
	});
}

export function approveRecording(recordingId: string): Promise<Recording> {
	return httpJson<Recording>(`/api/recordings/${recordingId}/approve`, { method: 'POST' });
}

export function discardRecording(recordingId: string): Promise<void> {
	return httpVoid(`/api/recordings/${recordingId}`, { method: 'DELETE' });
}

/** Cookie-authed same-origin playback URL for the RETAINED audio (404 after approval). */
export function audioUrl(recordingId: string): string {
	return `/api/recordings/${recordingId}/audio`;
}
