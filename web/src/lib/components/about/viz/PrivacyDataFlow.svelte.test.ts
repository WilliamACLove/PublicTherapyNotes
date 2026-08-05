// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, fireEvent } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import PrivacyDataFlow from './PrivacyDataFlow.svelte';

test('local mode: nothing leaves, no retention caveat', async () => {
	const { getByTestId, queryByTestId } = render(PrivacyDataFlow);
	await fireEvent.click(getByTestId('mode-local'));
	expect(getByTestId('viz-privacy-dataflow').getAttribute('data-mode')).toBe('local');
	expect(getByTestId('privacy-readout').textContent?.toLowerCase()).toContain('nothing');
	expect(queryByTestId('privacy-caveat')).toBe(null);
});

test('cloud mode: retention caveat present; the "what left" readout never shows the real name', async () => {
	const { getByTestId } = render(PrivacyDataFlow);
	await fireEvent.click(getByTestId('mode-cloud'));
	expect(getByTestId('viz-privacy-dataflow').getAttribute('data-mode')).toBe('cloud');
	expect(getByTestId('privacy-caveat')).toBeTruthy();
	// Walk to the "crossed" step; the readout must show only the placeholder, never "Maria".
	const next = getByTestId('privacy-next');
	await fireEvent.click(next); // step 1
	await fireEvent.click(next); // step 2 (crossed)
	const readout = getByTestId('privacy-readout').textContent ?? '';
	expect(readout).toContain('[PERSON_1]');
	expect(readout).not.toContain('Maria');
});

test('note node highlights in local mode when the current step targets the note (A1)', async () => {
	const { getByTestId, container } = render(PrivacyDataFlow);
	// Switch to local mode. The component defaults to step 0 (STEPS[0].on === 'note') and
	// switching to local does not reset the step index, so the note is still the current target.
	await fireEvent.click(getByTestId('mode-local'));
	expect(getByTestId('viz-privacy-dataflow').getAttribute('data-mode')).toBe('local');

	const noteHeading = Array.from(container.querySelectorAll('h4')).find((h) =>
		h.textContent?.includes('Your session note')
	);
	const noteNode = noteHeading?.closest('.node');
	expect(noteNode).not.toBeNull();
	// The highlight must not be hard-gated to cloud mode: in local mode, with the current
	// step targeting the note, the note node should still carry the .on highlight class.
	expect(noteNode?.classList.contains('on')).toBe(true);
});
