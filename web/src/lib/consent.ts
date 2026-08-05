// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** The standard consent language the therapist reads/gives to the client before the first
 * recording (FR-CAP-7). KEEP IN SYNC with services/api/app/consent.py CONSENT_TEMPLATE_VERSION —
 * bump BOTH when this text changes. The server stamps the version on every attestation. */
export const CONSENT_TEMPLATE_VERSION = '2026-08-01.1';

export const CONSENT_TEMPLATE = `I'd like to record today's session so my note-taking software can transcribe it and help me write your session note.

The recording is processed on equipment the practice controls — it is never sent to anyone else or to the cloud. The audio is deleted as soon as I've reviewed the transcript, and the transcript is deleted once your session note is complete. What's kept is the finished note — including, if needed, brief safety-related excerpts that become part of it.

You can say no, and you can withdraw this consent at any time — it won't affect your care.`;
