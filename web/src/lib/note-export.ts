// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { toBlocks } from './note-blocks';

/**
 * Renderings of a signed note for the clipboard Copy action. Both are pure
 * string -> string over `toBlocks` (headings are `**Heading**` lines), so the
 * exact bytes that reach the clipboard are unit-testable in isolation. The
 * copied payload is built only from the note's own text — never from review UI
 * (inline marks, trust receipt), which are not part of the note content.
 */

/** Trailing whitespace/newlines are noise in an exported block. */
function trimTrailing(s: string): string {
	return s.replace(/\s+$/, '');
}

/** Clean plain text: heading on its own line (no `**`, no invented punctuation),
 *  body verbatim, one blank line between blocks. Universal paste fallback. */
export function toPlainText(content: string): string {
	const parts: string[] = [];
	for (const block of toBlocks(content)) {
		const lines: string[] = [];
		if (block.heading !== null) lines.push(block.heading);
		const body = trimTrailing(block.body);
		if (body) lines.push(body);
		parts.push(lines.join('\n'));
	}
	return parts.join('\n\n');
}

function escapeHtml(s: string): string {
	return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** Minimal HTML fragment (bold headings) for rich paste targets. Escapes first,
 *  THEN turns intra-body newlines into `<br>`, so inserted `<br>`s survive. */
export function toHtml(content: string): string {
	const parts: string[] = [];
	for (const block of toBlocks(content)) {
		if (block.heading !== null) {
			parts.push(`<p><strong>${escapeHtml(block.heading)}</strong></p>`);
		}
		const body = trimTrailing(block.body);
		if (body) parts.push(`<p>${escapeHtml(body).replace(/\n/g, '<br>')}</p>`);
	}
	return parts.join('');
}
