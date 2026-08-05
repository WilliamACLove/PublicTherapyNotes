// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import AboutShell from './AboutShell.svelte';
import { DOCS } from './docs';

test('renders a nav entry per registered doc', () => {
	const { getByTestId } = render(AboutShell);
	const nav = getByTestId('about-nav');
	expect(nav.querySelectorAll('[data-doc-slug]').length).toBe(DOCS.length);
});

test('defaults to the first doc; selecting another switches the shown doc', async () => {
	const { getByTestId } = render(AboutShell);
	expect(getByTestId('about-doc').getAttribute('data-doc-slug')).toBe(DOCS[0].slug);
	if (DOCS.length > 1) {
		const second = getByTestId('about-nav').querySelectorAll('[data-doc-slug]')[1] as HTMLElement;
		await fireEvent.click(second);
		expect(getByTestId('about-doc').getAttribute('data-doc-slug')).toBe(DOCS[1].slug);
	}
});

test('initialSlug selects that doc (deep-link)', () => {
	const target = DOCS[DOCS.length - 1].slug;
	const { getByTestId } = render(AboutShell, { props: { initialSlug: target } });
	expect(getByTestId('about-doc').getAttribute('data-doc-slug')).toBe(target);
});

test('following the hash: a changed initialSlug switches the shown doc', async () => {
	const { getByTestId, rerender } = render(AboutShell, { props: { initialSlug: 'about' } });
	expect(getByTestId('about-doc').getAttribute('data-doc-slug')).toBe('about');
	await rerender({ initialSlug: 'privacy' });
	expect(getByTestId('about-doc').getAttribute('data-doc-slug')).toBe('privacy');
});
