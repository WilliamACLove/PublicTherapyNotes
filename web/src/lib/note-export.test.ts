// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test } from 'vitest';
import { toPlainText, toHtml } from './note-export';

// --- toPlainText ---

test('toPlainText: single heading + body, ** stripped', () => {
	expect(toPlainText('**Plan**\nClient will rest.')).toBe('Plan\nClient will rest.');
});

test('toPlainText: multiple blocks separated by one blank line', () => {
	expect(toPlainText('**Plan**\nDo X.\n**Response**\nClient engaged.')).toBe(
		'Plan\nDo X.\n\nResponse\nClient engaged.'
	);
});

test('toPlainText: headless preamble block keeps its body', () => {
	expect(toPlainText('Intro line.\n**Plan**\nDo X.')).toBe('Intro line.\n\nPlan\nDo X.');
});

test('toPlainText: multi-line body preserved verbatim', () => {
	expect(toPlainText('**Plan**\nLine one\nLine two')).toBe('Plan\nLine one\nLine two');
});

test('toPlainText: empty content yields empty string', () => {
	expect(toPlainText('')).toBe('');
});

test('toPlainText: special characters are NOT escaped (plain text)', () => {
	expect(toPlainText('**Plan**\nUse A & B < C.')).toBe('Plan\nUse A & B < C.');
});

// --- toHtml ---

test('toHtml: single heading + body', () => {
	expect(toHtml('**Plan**\nClient will rest.')).toBe(
		'<p><strong>Plan</strong></p><p>Client will rest.</p>'
	);
});

test('toHtml: multiple blocks', () => {
	expect(toHtml('**Plan**\nDo X.\n**Response**\nClient engaged.')).toBe(
		'<p><strong>Plan</strong></p><p>Do X.</p><p><strong>Response</strong></p><p>Client engaged.</p>'
	);
});

test('toHtml: headless preamble block', () => {
	expect(toHtml('Intro line.\n**Plan**\nDo X.')).toBe(
		'<p>Intro line.</p><p><strong>Plan</strong></p><p>Do X.</p>'
	);
});

test('toHtml: intra-body newline becomes <br>', () => {
	expect(toHtml('**Plan**\nLine one\nLine two')).toBe(
		'<p><strong>Plan</strong></p><p>Line one<br>Line two</p>'
	);
});

test('toHtml: HTML special chars are escaped in heading and body', () => {
	expect(toHtml('**A & B**\nUse < and > and &.')).toBe(
		'<p><strong>A &amp; B</strong></p><p>Use &lt; and &gt; and &amp;.</p>'
	);
});

test('toHtml: empty content yields empty string', () => {
	expect(toHtml('')).toBe('');
});
