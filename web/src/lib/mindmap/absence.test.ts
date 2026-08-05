// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { describe, expect, test } from 'vitest';
import { absenceCopy, ABSENCE_GLYPH } from './absence';

describe('absenceCopy', () => {
	test('reason "deleted" says the material was deleted, and never names an act or a date', () => {
		const text = absenceCopy({ reason: 'deleted' });
		expect(text).toMatch(/deleted/i);
		expect(text).not.toMatch(/when you signed/i);
		expect(text).not.toMatch(/you deleted/i); // no act attributed to the clinician specifically
		expect(text).not.toMatch(/\d{4}-\d{2}-\d{2}/); // no date
	});

	test('reason "unknown" makes no claim about what happened', () => {
		const text = absenceCopy({ reason: 'unknown' });
		expect(text).not.toMatch(/deleted/i);
		expect(text).not.toMatch(/when you signed/i);
		expect(text).not.toMatch(/purge/i);
	});

	test('a missing source_absence (null/undefined) is treated the same as "unknown" — no claim', () => {
		expect(absenceCopy(null)).toBe(absenceCopy({ reason: 'unknown' }));
		expect(absenceCopy(undefined)).toBe(absenceCopy({ reason: 'unknown' }));
	});

	test('the on-card glyph never mentions signing, custody location, or a specific act', () => {
		expect(ABSENCE_GLYPH).not.toMatch(/signed/i);
		expect(ABSENCE_GLYPH).not.toMatch(/computer|device/i); // custody framing, never location framing
	});
});
