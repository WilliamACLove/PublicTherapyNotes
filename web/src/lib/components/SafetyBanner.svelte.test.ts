// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import SafetyBanner from './SafetyBanner.svelte';
import type { SafetyView } from '$lib/api/activities';

// A8: on a superseded (amended-away, read-only) note, the safety banner must still
// surface ALL detected content in full (P0-2 — safety content is never dropped) but
// hide the interactive acknowledge / over-call / review-acknowledge controls, which
// are meaningless on a version already amended away.

function fixtureWithUnacknowledgedDetection(): SafetyView {
	return {
		receipt_state: 'needs-review',
		scan_incomplete: false,
		counts: { total: 1, acknowledged: 0, not_in_note: 1 },
		detections: [
			{
				id: 'det-1',
				category: 'suicidal_ideation',
				span_text: 'I have been thinking about ending it.',
				in_note: false,
				acknowledged: false
			}
		]
	};
}

test('superseded (readonly): shows detected safety content but hides acknowledge/over-call controls', () => {
	const { queryByTestId, getByTestId, getByText } = render(SafetyBanner, {
		props: {
			safety: fixtureWithUnacknowledgedDetection(),
			reviewAcknowledged: false,
			readonly: true,
			onAcknowledgeDetection: async () => {},
			onAcknowledgeReview: async () => {},
			onReportOverCall: async () => {}
		}
	});

	// Content still surfaced (P0-2): the banner, category, and verbatim span text are present.
	const banner = getByTestId('safety-banner');
	expect(banner).not.toBeNull();
	expect(banner.getAttribute('data-readonly')).toBe('true');
	expect(getByTestId('safety-category').textContent).toContain('Suicidal ideation');
	expect(getByText(/I have been thinking about ending it\./)).not.toBeNull();

	// Interactive controls hidden on a superseded note.
	expect(queryByTestId('safety-acknowledge-button')).toBeNull();
	expect(queryByTestId('safety-overcall-button')).toBeNull();
	expect(queryByTestId('safety-acknowledge-review-button')).toBeNull();
});

test('current note (not readonly): interactive controls present', () => {
	const { getByTestId } = render(SafetyBanner, {
		props: {
			safety: fixtureWithUnacknowledgedDetection(),
			reviewAcknowledged: false,
			readonly: false,
			onAcknowledgeDetection: async () => {},
			onAcknowledgeReview: async () => {},
			onReportOverCall: async () => {}
		}
	});

	const banner = getByTestId('safety-banner');
	expect(banner.getAttribute('data-readonly')).toBe('false');
	expect(getByTestId('safety-acknowledge-button')).not.toBeNull();
	expect(getByTestId('safety-overcall-button')).not.toBeNull();
});

test('readonly with scan_incomplete: review-acknowledge button hidden, incomplete status text still shown', () => {
	const safety: SafetyView = {
		receipt_state: 'incomplete',
		scan_incomplete: true,
		counts: { total: 0, acknowledged: 0, not_in_note: 0 },
		detections: []
	};
	const { queryByTestId, getByText } = render(SafetyBanner, {
		props: {
			safety,
			reviewAcknowledged: false,
			readonly: true,
			onAcknowledgeDetection: async () => {},
			onAcknowledgeReview: async () => {},
			onReportOverCall: async () => {}
		}
	});

	expect(getByText("Safety scan didn't finish")).not.toBeNull();
	expect(queryByTestId('safety-acknowledge-review-button')).toBeNull();
});

// Retention slice 1 fix-round: `not-checked` (amend with no source to scan) must render its
// OWN banner — before this fix `visible` only checked `detections.length > 0 ||
// scan_incomplete`, and `not-checked` trips neither, so the banner silently vanished (looking
// identical to a clean scan). It must also never borrow `incomplete`'s "didn't finish" copy,
// which implies a scan attempt that this state never had, and must never assert the source
// was deleted (amend can't tell deleted from never-joined).
test('not-checked: banner still renders, with copy distinct from incomplete, never claims deletion', () => {
	const safety: SafetyView = {
		receipt_state: 'not-checked',
		scan_incomplete: false,
		counts: { total: 0, acknowledged: 0, not_in_note: 0 },
		detections: []
	};
	const { getByTestId, queryByText, queryByTestId } = render(SafetyBanner, {
		props: {
			safety,
			reviewAcknowledged: false,
			readonly: false,
			onAcknowledgeDetection: async () => {},
			onAcknowledgeReview: async () => {},
			onReportOverCall: async () => {}
		}
	});

	const banner = getByTestId('safety-banner');
	expect(banner.getAttribute('data-state')).toBe('not-checked');
	expect(queryByText("Safety scan didn't finish")).toBeNull();
	expect(queryByText(/wasn't checked/i)).not.toBeNull();
	expect(queryByText(/delete/i)).toBeNull();
	// scan_incomplete stays false for this state (D6 — amend/its sign are never blocked), so
	// the review-acknowledge affordance (which keys on scan_incomplete, not receipt_state)
	// must not appear here.
	expect(queryByTestId('safety-acknowledge-review-button')).toBeNull();
});

// Retention slice 1 fix-round, Important 2: `not-checked` fires for ANY empty amend input,
// including a recorded note whose transcript the therapist chose to KEEP — where session
// material genuinely exists but `amend` never joins it in. The banner must claim only that the
// scan didn't run, never assert WHY (no "no session material" cause-claim), matching the reason
// `source_absent` was renamed to `not_run` in the first place.
test('not-checked: the subtitle never claims a cause ("no session material") — only that the scan did not run', () => {
	const safety: SafetyView = {
		receipt_state: 'not-checked',
		scan_incomplete: false,
		counts: { total: 0, acknowledged: 0, not_in_note: 0 },
		detections: []
	};
	const { getByTestId } = render(SafetyBanner, {
		props: {
			safety,
			reviewAcknowledged: false,
			readonly: false,
			onAcknowledgeDetection: async () => {},
			onAcknowledgeReview: async () => {},
			onReportOverCall: async () => {}
		}
	});
	const banner = getByTestId('safety-banner');
	expect(banner.textContent).not.toMatch(/session material/i);
	expect(banner.textContent).toMatch(/safety scan didn't run/i);
});
