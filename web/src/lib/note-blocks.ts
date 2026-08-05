// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** A note rendered as heading/body blocks — shared by NoteView and ModelAudit. */
export interface Block {
	heading: string | null;
	body: string;
}

export function toBlocks(text: string): Block[] {
	const lines = text.split('\n');
	const result: Block[] = [];
	let current: Block = { heading: null, body: '' };
	for (const line of lines) {
		const match = /^\*\*(.+)\*\*$/.exec(line.trim());
		if (match) {
			if (current.heading !== null || current.body.trim()) result.push(current);
			current = { heading: match[1], body: '' };
		} else {
			current.body += (current.body ? '\n' : '') + line;
		}
	}
	if (current.heading !== null || current.body.trim()) result.push(current);
	return result;
}
