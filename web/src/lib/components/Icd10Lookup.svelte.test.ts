// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, afterEach, vi } from 'vitest';
import Icd10Lookup from './Icd10Lookup.svelte';

afterEach(() => vi.unstubAllGlobals());

test('collapsed by default; toggling opens the search', async () => {
	const { getByTestId, queryByTestId } = render(Icd10Lookup);
	expect(queryByTestId('icd10-search')).toBe(null);
	await fireEvent.click(getByTestId('icd10-toggle'));
	expect(getByTestId('icd10-lookup').getAttribute('data-open')).toBe('true');
	expect(getByTestId('icd10-search')).toBeTruthy();
});

test('toggle has aria-controls pointing at the region id', () => {
	const { getByTestId } = render(Icd10Lookup);
	const toggle = getByTestId('icd10-toggle');
	const controls = toggle.getAttribute('aria-controls');
	expect(controls).toBeTruthy();
	expect(document.getElementById(controls!)).not.toBeNull();
});

test('empty query shows a hint (no rows); typing filters', async () => {
	const { getByTestId, queryAllByTestId } = render(Icd10Lookup);
	await fireEvent.click(getByTestId('icd10-toggle'));
	expect(queryAllByTestId('icd10-copy').length).toBe(0); // hint, not rows
	await fireEvent.input(getByTestId('icd10-search'), { target: { value: 'anxiety' } });
	await waitFor(() => expect(queryAllByTestId('icd10-copy').length).toBeGreaterThan(0));
});

test('Copy writes the code and flips that row to copied', async () => {
	const writeText = vi.fn().mockResolvedValue(undefined);
	vi.stubGlobal('navigator', { clipboard: { writeText } });
	const { getByTestId, queryAllByTestId } = render(Icd10Lookup);
	await fireEvent.click(getByTestId('icd10-toggle'));
	await fireEvent.input(getByTestId('icd10-search'), { target: { value: 'F41.1' } });
	const btn = (await waitFor(() => {
		const b = queryAllByTestId('icd10-copy');
		expect(b.length).toBeGreaterThan(0);
		return b;
	}))[0];
	await fireEvent.click(btn);
	await waitFor(() => expect(writeText).toHaveBeenCalledWith('F41.1'));
	expect(btn.getAttribute('data-copy-state')).toBe('copied');
});

test('clipboard rejection surfaces the honest error state', async () => {
	vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockRejectedValue(new Error('x')) } });
	const { getByTestId, queryAllByTestId } = render(Icd10Lookup);
	await fireEvent.click(getByTestId('icd10-toggle'));
	await fireEvent.input(getByTestId('icd10-search'), { target: { value: 'F41.1' } });
	const btn = (await waitFor(() => queryAllByTestId('icd10-copy')))[0];
	await fireEvent.click(btn);
	await waitFor(() => expect(btn.getAttribute('data-copy-state')).toBe('error'));
});

test('provenance footer shows the edition, compiled date, and update cadence', async () => {
	const { getByTestId } = render(Icd10Lookup);
	await fireEvent.click(getByTestId('icd10-toggle'));
	const prov = getByTestId('icd10-provenance').textContent ?? '';
	expect(prov).toContain('ICD-10-CM');
	expect(prov).toContain('FY2026');
	expect(prov).toContain('2026-07-16');
	expect(prov.toLowerCase()).toContain('annually');
	expect(prov).toContain('NLM'); // the verification source is surfaced
});

test('completeness caveat is visible whenever the section is open', async () => {
	const { getByTestId } = render(Icd10Lookup);
	await fireEvent.click(getByTestId('icd10-toggle'));
	const caveat = getByTestId('icd10-caveat').textContent ?? '';
	expect(caveat).toContain('curated');
	expect(caveat).toContain('not the full set');
});

test('empty-state wording makes non-exhaustiveness explicit', async () => {
	const { getByTestId } = render(Icd10Lookup);
	await fireEvent.click(getByTestId('icd10-toggle'));
	await fireEvent.input(getByTestId('icd10-search'), { target: { value: 'zzzznotacode' } });
	await waitFor(() => {
		const sectionText = getByTestId('icd10-lookup').textContent ?? '';
		expect(sectionText).toContain('common-code set');
	});
	const sectionText = getByTestId('icd10-lookup').textContent ?? '';
	expect(sectionText).toContain('full ICD-10-CM');
});
