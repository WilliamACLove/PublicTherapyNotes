// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { render } from '@testing-library/svelte';
import { describe, expect, test } from 'vitest';
import MindmapEgressReceipt from './MindmapEgressReceipt.svelte';

describe('MindmapEgressReceipt', () => {
	test("local provenance reads as custody-framed, never \"your device\" (state=local)", () => {
		const { getByTestId } = render(MindmapEgressReceipt, {
			props: { provenance: { egress: false, provider: 'local', tier: 1, entities_redacted: 0 } }
		});
		const el = getByTestId('receipt-egress');
		expect(el.getAttribute('data-state')).toBe('local');
		expect(el.textContent).toMatch(/on equipment you control/i);
	// 'on your device' is false on a LAN deployment — the doctrine is custody, not location.
	expect(el.textContent).not.toMatch(/on your (device|computer)/i);
	});

	test('cloud provenance shows entities removed + provider + the custody-framed grounding line (state=cloud)', () => {
		const { getByTestId } = render(MindmapEgressReceipt, {
			props: { provenance: { egress: true, provider: 'anthropic', tier: 4, entities_redacted: 3 } }
		});
		const el = getByTestId('receipt-egress');
		expect(el.getAttribute('data-state')).toBe('cloud');
		expect(el.textContent).toMatch(/3 identifiers removed/i);
		expect(el.textContent).toMatch(/verbatim quote, checked there/i);
	expect(el.textContent).not.toMatch(/on your (device|computer)/i);
	});

	test('malformed/null provenance is the honest pending line, never a false green (state=pending)', () => {
		const { getByTestId } = render(MindmapEgressReceipt, { props: { provenance: null } });
		const el = getByTestId('receipt-egress');
		expect(el.getAttribute('data-state')).toBe('pending');
		// By the time this renders, the generation call has already resolved — the copy must not
		// read as "still loading"; it must be an honest, never-green "not confirmed" statement.
		expect(el.textContent).toMatch(/wasn.t reported/i);
		expect(el.textContent).toMatch(/not confirmed/i);
		expect(el.textContent).not.toMatch(/checking/i);
	});
});
