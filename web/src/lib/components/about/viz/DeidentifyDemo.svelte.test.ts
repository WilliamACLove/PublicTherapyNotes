// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import DeidentifyDemo from './DeidentifyDemo.svelte';

test('"you" view shows the real name; "cloud" view shows only placeholders + a legend', async () => {
	const { getByTestId, queryByTestId } = render(DeidentifyDemo);
	expect(getByTestId('viz-deidentify').getAttribute('data-view')).toBe('you');
	expect(getByTestId('deid-note').textContent).toContain('Maria R.');
	expect(queryByTestId('deid-legend')).toBe(null);

	await fireEvent.click(getByTestId('deid-cloud'));
	expect(getByTestId('viz-deidentify').getAttribute('data-view')).toBe('cloud');
	const note = getByTestId('deid-note').textContent ?? '';
	expect(note).toContain('[PERSON_1]');
	expect(note).not.toContain('Maria');
	// the legend maps each real identifier to its placeholder
	expect(getByTestId('deid-legend').textContent).toContain('Maria R.');
	expect(getByTestId('deid-legend').textContent).toContain('[PERSON_1]');
});
