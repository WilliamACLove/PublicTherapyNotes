// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import LifecycleStepper from './LifecycleStepper.svelte';

test('renders six steps and defaults to the first', () => {
	const { getByTestId } = render(LifecycleStepper);
	expect(getByTestId('viz-lifecycle').getAttribute('data-step')).toBe('0');
	for (let n = 0; n < 6; n++) expect(getByTestId(`lifecycle-step-${n}`)).toBeTruthy();
});

test('advancing changes the step and shows its honesty line', async () => {
	const { getByTestId } = render(LifecycleStepper);
	await fireEvent.click(getByTestId('lifecycle-step-2')); // "Check"
	expect(getByTestId('viz-lifecycle').getAttribute('data-step')).toBe('2');
	expect(getByTestId('viz-lifecycle').textContent?.toLowerCase()).toContain('grey is not green');
});
