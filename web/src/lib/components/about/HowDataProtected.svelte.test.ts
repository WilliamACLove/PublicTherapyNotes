// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, waitFor } from '@testing-library/svelte';
import { describe, expect, it, test, vi } from 'vitest';
import HowDataProtected from './HowDataProtected.svelte';
import * as statusApi from '$lib/api/status';

vi.mock('$lib/api/status', () => ({ getStatus: vi.fn() }));

test('embeds both visualizations and cross-links the proof surfaces', async () => {
	vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
	const { getByTestId } = render(HowDataProtected);
	expect(getByTestId('viz-privacy-dataflow')).toBeTruthy();
	expect(getByTestId('viz-deidentify')).toBeTruthy();
	expect(getByTestId('receipt-link')).toBeTruthy();
	expect(getByTestId('audit-link')).toBeTruthy();
});

test('encryption ON → "stored encrypted" copy', async () => {
	vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: true });
	const { getByTestId } = render(HowDataProtected);
	await waitFor(() =>
		expect(getByTestId('encryption-line').textContent?.toLowerCase()).toContain('encrypted')
	);
});

test('encryption OFF → no false encryption claim', async () => {
	vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
	const { getByTestId } = render(HowDataProtected);
	// default render (pre-resolve) is the OFF copy too, so this holds throughout
	expect(getByTestId('encryption-line').textContent?.toLowerCase()).not.toContain('encrypted');
});

describe('HowDataProtected cross-links', () => {
	it('does not render dead href="/" anchors for the receipt/audit references', () => {
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		const { container } = render(HowDataProtected);
		const dead = Array.from(container.querySelectorAll('a')).filter(
			(a) => a.getAttribute('href') === '/'
		);
		expect(dead.length).toBe(0);
		// The copy is preserved as text (data-testids retained on the span).
		expect(container.querySelector('[data-testid="receipt-link"]')?.textContent).toContain(
			'trust receipt'
		);
		expect(container.querySelector('[data-testid="audit-link"]')?.textContent).toContain(
			'What the AI saw'
		);
	});
});

describe('HowDataProtected — session-source retention', () => {
	test('the docs explain both controls and all three levels', async () => {
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		const doc = render(HowDataProtected).container;
		expect(doc.textContent).toMatch(/my own notes/i);
		expect(doc.textContent).toMatch(/session transcripts/i);
		expect(doc.textContent).toMatch(/every client|one client|a single session/i);
	});

	test('the docs state the amend cost of not keeping her own notes', () => {
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		expect(render(HowDataProtected).container.textContent).toMatch(
			/checked against what you originally wrote/i
		);
	});

	test('the docs say plainly what survives a deletion', () => {
		/** The parent spec assigns this to slice 2: an AI label or connection reasoning is the
		 *  model's paraphrase, not a verbatim copy, and survives every purge. Letting "deleted"
		 *  read as absolute in the one document written to prevent false claims would be exactly
		 *  the failure it exists to prevent. */
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		const text = render(HowDataProtected).container.textContent ?? '';
		expect(text).toMatch(/in its own words|paraphrase/i);
		expect(text).toMatch(/stays? on your mindmap|remains? on your mindmap/i);
	});

	test('the docs distinguish archiving a client from deleting anything', () => {
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		const text = render(HowDataProtected).container.textContent ?? '';
		expect(text).toMatch(/archiv/i);
		expect(text).toMatch(/signed notes can't be deleted|cannot be deleted/i);
	});

	test('the retention section uses custody framing', () => {
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		const text = render(HowDataProtected).container.textContent ?? '';
		expect(text).toMatch(/equipment you control/i);
		expect(text).not.toMatch(/on your (device|computer)/i);
	});

	test('the docs never claim a transcript can never be kept — sign() keeps it when retained', () => {
		/** Review finding 2026-07-29: the pre-existing "Session recordings" section asserted
		 *  "There is no setting that keeps them," which this slice made false — sign() (
		 *  activities.py) only deletes the SessionRecording when the resolved retain_transcript
		 *  decision is false. Left uncorrected, the page would contradict its own new section two
		 *  paragraphs later. */
		vi.mocked(statusApi.getStatus).mockResolvedValue({ phiEncryptionAtRest: false });
		const text = render(HowDataProtected).container.textContent ?? '';
		expect(text).not.toMatch(/no setting that keeps/i);
		expect(text).toMatch(/keep the transcript/i);
	});
});
