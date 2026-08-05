// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import HowItWorks from './HowItWorks.svelte';

test('embeds the lifecycle stepper and states the no-fabrication mechanism', () => {
	const { getByTestId } = render(HowItWorks);
	expect(getByTestId('viz-lifecycle')).toBeTruthy();
	expect(getByTestId('how-it-works-doc').textContent?.toLowerCase()).toContain(
		'does not add facts of its own'
	);
});

test('does not render a dead href="/" anchor for the "What the AI saw" mention', () => {
	const { container, getByTestId } = render(HowItWorks);
	const dead = Array.from(container.querySelectorAll('a')).filter(
		(a) => a.getAttribute('href') === '/'
	);
	expect(dead.length).toBe(0);
	expect(getByTestId('audit-mention').textContent).toContain('What the AI saw');
});
