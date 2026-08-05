// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test } from 'vitest';
import { ICD10_CODES, ICD10_SOURCE, searchIcd10 } from './icd10-codes';

test('searchIcd10: matches by code prefix (case/dot tolerant)', () => {
	const byUpper = searchIcd10('F41');
	expect(byUpper.some((c) => c.code === 'F41.1')).toBe(true);
	expect(byUpper.every((c) => c.code.startsWith('F41'))).toBe(true);
	// lower-case + a typed dot still matches the code
	expect(searchIcd10('f41.1').some((c) => c.code === 'F41.1')).toBe(true);
});

test('searchIcd10: matches by description substring, case-insensitive', () => {
	const r = searchIcd10('anxiety');
	expect(r.some((c) => c.code === 'F41.1')).toBe(true);
	expect(r.every((c) => c.description.toLowerCase().includes('anxiety'))).toBe(true);
});

test('searchIcd10: empty/blank query returns nothing (UI shows a hint instead)', () => {
	expect(searchIcd10('')).toEqual([]);
	expect(searchIcd10('   ')).toEqual([]);
});

test('searchIcd10: no match returns empty; result cap honored', () => {
	expect(searchIcd10('zzzznotacode')).toEqual([]);
	expect(searchIcd10('disorder', 3).length).toBeLessThanOrEqual(3);
});

test('data integrity: every code is well-formed and unique, descriptions non-empty', () => {
	expect(ICD10_CODES.length).toBeGreaterThan(50);
	const seen = new Set<string>();
	for (const c of ICD10_CODES) {
		expect(c.code).toMatch(/^[A-Z]\d/); // ICD-10-CM: a letter then a digit
		expect(c.description.trim().length).toBeGreaterThan(0);
		expect(c.category.trim().length).toBeGreaterThan(0);
		expect(seen.has(c.code)).toBe(false); // no duplicates
		seen.add(c.code);
	}
});

test('ICD10_SOURCE carries a complete provenance receipt', () => {
	expect(ICD10_SOURCE.codeSet).toBeTruthy();
	expect(ICD10_SOURCE.edition).toBeTruthy();
	expect(ICD10_SOURCE.compiledOn).toMatch(/^\d{4}-\d{2}-\d{2}$/);
	expect(ICD10_SOURCE.updateSchedule.toLowerCase()).toContain('annually');
	expect(ICD10_SOURCE.sourceUrl).toMatch(/^https?:\/\//);
	expect(ICD10_SOURCE.verifiedVia).toMatch(/NLM/); // codes verified against the authoritative source
});
