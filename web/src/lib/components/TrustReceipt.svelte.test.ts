// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, screen } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import TrustReceipt from './TrustReceipt.svelte';
import type { Provenance, AttemptedEgress } from '$lib/api/activities';

// The trust receipt's privacy line, driven by the real `provenanceState` prop. The line
// lives in the always-visible <summary>, so it's in the DOM regardless of expand state.

function local(): Provenance {
	return { provider: 'local', egress: false, entities_redacted: 0, tier: 1 };
}
function cloud(entities_redacted: number): Provenance {
	return { provider: 'anthropic', egress: true, entities_redacted, tier: 4 };
}

test('local: affirmative green, custody-framed (never "your device" — false on a LAN)', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: local() } }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('local');
	expect(line.textContent).toContain('stayed on equipment you control');
	expect(line.textContent).not.toMatch(/on your (device|computer)/i);
	expect(line.className).toContain('text-sage');
});

test('cloud, N identifiers: honest ochre — never the green local line, never an alarm', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: cloud(9) } }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('cloud');
	expect(line.textContent).toContain('9 identifiers removed');
	expect(line.textContent).toContain('Claude');
	// grey≠green on the privacy axis, and never an alarm:
	expect(line.className).not.toContain('text-sage');
	expect(line.className).not.toContain('text-terracotta');
	expect(line.textContent).not.toContain('stayed on equipment you control — nothing was sent');
});

test('cloud, zero identifiers: honest no-identifiers variant', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: cloud(0) } }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('cloud');
	expect(line.textContent).toContain('sent to Claude');
	expect(line.textContent).toContain('no identifiers were found');
});

test('null provenanceState: honest pending, not a guessed state', () => {
	const { getByTestId } = render(TrustReceipt, { props: { provenanceState: null } });
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('pending');
});

test('non-number entities_redacted coerces to the 0-count variant, never NaN', () => {
	const malformed = {
		provider: 'anthropic',
		egress: true,
		entities_redacted: null as unknown as number,
		tier: 4
	} satisfies Provenance;
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: malformed } }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('cloud');
	expect(line.textContent).toContain('no identifiers were found');
	expect(line.textContent).not.toContain('NaN');
});

test('singular: "1 identifier removed" (no plural s)', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: cloud(1) } }
	});
	const line = getByTestId('receipt-egress');
	expect(line.textContent).toContain('1 identifier removed');
	expect(line.textContent).not.toContain('1 identifiers');
});

test('a version with no model run says so, terminally, with no clock', () => {
	render(TrustReceipt, { provenanceState: { kind: 'no-generation' } });
	const line = screen.getByTestId('receipt-egress');
	expect(line.textContent).toContain(
'No model ran on this version.'
	);
	expect(line.getAttribute('data-state')).toBe('no-generation');
	// Never the green "stayed local" claim — no processing decision was ever made here.
	expect(line.textContent).not.toMatch(/stayed on equipment you control/);
	// The clock belongs to `pending` alone — a terminal state rendering it would reintroduce
	// exactly the "permanent spinner asserting an ongoing action that isn't happening" defect
	// this task exists to fix.
	expect(line.querySelector('svg')?.getAttribute('class')).not.toMatch(/lucide-clock/);
});

test('a pre-receipt record says there is no record, without guessing', () => {
	render(TrustReceipt, { provenanceState: { kind: 'no-record' } });
	const line = screen.getByTestId('receipt-egress');
	expect(line.textContent).toContain(
"This note was drafted before this receipt existed, so there's no record of where it was processed."
	);
	expect(line.getAttribute('data-state')).toBe('no-record');
	expect(line.querySelector('svg')?.getAttribute('class')).not.toMatch(/lucide-clock/);
});

test('the pending line survives only while provenance has not loaded', () => {
	render(TrustReceipt, { provenanceState: null });
	expect(screen.getByTestId('receipt-egress').textContent).toContain(
'Checking where this note was processed…'
	);
	expect(screen.getByTestId('receipt-egress').getAttribute('data-state')).toBe('pending');
});

// --- Fix wave, Important 4: "not yet fetched" and "the fetch failed" are different states -------

test('not yet fetched: the pending line, and the clock that belongs to it', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: null, provenanceUnavailable: false }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('pending');
	expect(line.textContent).toContain('Checking where this note was processed…');
	// The clock is the pending state's own mark — this is the positive half of the pair with the
	// failure test below, so "no clock there" cannot pass by the icon simply never rendering.
	expect(line.querySelector('svg')?.getAttribute('class')).toMatch(/lucide-clock/);
});

test('a FAILED provenance read says so terminally — never "Checking…", never a clock', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: null, provenanceUnavailable: true }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('unavailable');
	expect(line.textContent).toContain("Couldn't check where this note was processed.");
	// Not the pending claim: nothing is being checked, and nothing will be — the read is not
	// retried.
	expect(line.textContent).not.toContain('Checking where this note was processed');
	// Not a claim in either direction: no "no model ran", no green local line.
	expect(line.textContent).not.toContain('No model ran on this version');
	expect(line.textContent).not.toMatch(/stayed on equipment you control/);
	// Grey ≠ green, and never an alarm.
	expect(line.className).toContain('text-ink-muted');
	expect(line.className).not.toContain('text-sage');
	expect(line.className).not.toContain('text-terracotta');
	// The clock belongs to `pending` alone.
	expect(line.querySelector('svg')?.getAttribute('class')).not.toMatch(/lucide-clock/);
	expect(line.querySelector('svg')?.getAttribute('class')).toMatch(/lucide-circle-dashed/);
});

test('a terminal provenance state ignores provenanceUnavailable entirely', () => {
	// The flag only ever disambiguates the `null` case — a resolved read still speaks for itself.
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: local() }, provenanceUnavailable: true }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('local');
	expect(line.textContent).toContain('stayed on equipment you control');
});

// --- A generation that died AFTER the de-identified note had already left (2026-08-01) --------
//
// Wording approved by the maintainer, and its reasoning is the point. An earlier draft — "What
// reached it, we can't confirm" — was rejected for implying we don't know WHAT was sent or where
// it went: "they'll think that all of their data was sent into the unknown and could be in
// anyone's hands, which isn't true and would be incredibly stressful for the user." We know
// exactly what was sent, the firewall ran before it left, and the only unknown is arrival.

function attempt(entities_redacted = 3): AttemptedEgress {
	return { provider: 'anthropic', entities_redacted, tier: 4 };
}

test('a failed post-egress attempt is disclosed, and never as "No model ran on this version."', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'no-generation' }, attemptedEgress: attempt() }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('attempt-no-response');
	expect(line.textContent).toContain(
		"The de-identified note was sent to Claude with 3 identifiers removed first. " +
			"No answer came back, so we can't confirm it arrived."
	);
	// The claim this whole item exists to remove: a note whose material reached an outside
	// company must never read as one no model ever touched.
	expect(line.textContent).not.toContain('No model ran on this version');
	// Calm ochre, the egress colour — never the green local line, never an alarm.
	expect(line.className).toContain('text-ochre');
	expect(line.className).not.toContain('text-sage');
	expect(line.className).not.toContain('text-terracotta');
});

test('the uncertainty is scoped to arrival — never to what was sent or where it went', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'no-generation' }, attemptedEgress: attempt() }
	});
	const text = getByTestId('receipt-egress').textContent ?? '';
	// What we can prove is stated flatly: the payload, the de-identification, the destination.
	expect(text).toContain('The de-identified note was sent to');
	// The rejected shape, and its family — no doubt may attach to the CONTENT that left.
	expect(text).not.toMatch(/what reached/i);
	expect(text).not.toMatch(/can.t confirm what/i);
	expect(text).not.toMatch(/(unknown|unclear|not sure) what/i);
});

test('zero identifiers: the honest no-identifiers variant, never a fabricated count', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'no-generation' }, attemptedEgress: attempt(0) }
	});
	const text = getByTestId('receipt-egress').textContent ?? '';
	expect(text).toContain('sent to Claude (no identifiers were found to remove)');
	expect(text).toContain("No answer came back, so we can't confirm it arrived.");
	expect(text).not.toContain('0 identifiers');
});

test('singular: "1 identifier removed first"', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'no-generation' }, attemptedEgress: attempt(1) }
	});
	const text = getByTestId('receipt-egress').textContent ?? '';
	expect(text).toContain('1 identifier removed first');
	expect(text).not.toContain('1 identifiers');
});

test('a failed cloud attempt over a LOCAL draft: both truths, and no "nothing was sent anywhere"', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: {
			provenanceState: { kind: 'generated', value: local() },
			attemptedEgress: attempt()
		}
	});
	const line = getByTestId('receipt-egress');
	const text = line.textContent ?? '';
	// The visible draft really was drafted locally — that stays true and stays said.
	expect(text).toContain('This note was drafted on equipment you control.');
	// ...but its material later reached the provider she chose, so the absolute claim must go.
	expect(text).not.toContain('nothing was sent anywhere');
	expect(text).toContain('The de-identified note was sent to Claude');
	// Green would now be a false green.
	expect(line.className).not.toContain('text-sage');
	expect(line.className).toContain('text-ochre');
});

test('a failed attempt after a CLOUD draft keeps both lines, each about its own run', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: {
			provenanceState: { kind: 'generated', value: cloud(9) },
			attemptedEgress: attempt()
		}
	});
	const text = getByTestId('receipt-egress').textContent ?? '';
	expect(text).toContain('9 identifiers removed'); // the run that produced the visible note
	expect(text).toContain('with 3 identifiers removed first'); // the run that produced nothing
});

test('no attempt: every existing line is untouched', () => {
	const { getByTestId } = render(TrustReceipt, {
		props: { provenanceState: { kind: 'generated', value: local() }, attemptedEgress: null }
	});
	const line = getByTestId('receipt-egress');
	expect(line.getAttribute('data-state')).toBe('local');
	expect(line.textContent).toContain('stayed on equipment you control — nothing was sent anywhere.');
});
