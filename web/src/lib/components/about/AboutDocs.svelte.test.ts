// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render } from '@testing-library/svelte';
import { expect, test } from 'vitest';
import AboutShell from './AboutShell.svelte';
import Faq from './Faq.svelte';
import HowDataProtected from './HowDataProtected.svelte';
import HowDoI from './HowDoI.svelte';
import { DOCS } from './docs';

test('the full set of five docs is registered in order', () => {
	expect(DOCS.map((d) => d.slug)).toEqual(['about', 'how-it-works', 'privacy', 'faq', 'how-do-i']);
});

test('every registered doc mounts without error when selected', async () => {
	for (const doc of DOCS) {
		const { getByTestId, unmount } = render(AboutShell, { props: { initialSlug: doc.slug } });
		expect(getByTestId('about-doc').getAttribute('data-doc-slug')).toBe(doc.slug);
		unmount();
	}
});

test('privacy doc covers session recordings: consent, ephemeral audio by default, no cloud, retention is a real choice', () => {
	/** Review finding 2026-07-29 (retention slice 2, task 13): this test used to assert
	 *  'no setting that keeps them', a claim the slice made false — sign() (activities.py)
	 *  only deletes the SessionRecording when the resolved retain_transcript decision is
	 *  false. Updated to assert the corrected, honest default-plus-choice framing instead of
	 *  re-encoding the stale absolute. */
	const { container } = render(HowDataProtected);
	const text = container.textContent ?? '';
	expect(text).toContain('Session recordings');
	expect(text).toContain('consent');
	// the attestation is honestly described as the therapist's log, not a client signature
	expect(text.toLowerCase()).toContain('your attestation');
	// audio is always ephemeral — no retention setting touches the audio itself
	expect(text).toContain('deleted the moment you approve');
	// the transcript's default is ephemeral too, but it is a default, not an absolute rule
	expect(text).toContain('By default, the transcript is deleted too');
	expect(text).toContain('keep the transcript');
	expect(text).not.toContain('no setting that keeps them');
	expect(text).toContain("What remains, when you don't keep it, is the finished note");
	expect(text).toContain('acknowledged as its safety record');
	expect(text).not.toContain('only the finished note is kept, ever');
	// custody framing, never "never leaves your computer"
	expect(text).toContain('equipment you control');
	expect(text).not.toContain('never leaves your computer');
	// the Tier-1 pin
	expect(text).toContain('cloud models are unavailable');
});

test('FAQ covers recording', () => {
	const { container } = render(Faq);
	const text = container.textContent ?? '';
	expect(text).toContain('record');
	expect(text).toContain('equipment you control');
	// the honest retention claim (C-1 fix wave): the note plus its acknowledged safety excerpts
	expect(text).toContain('plus any safety excerpts you acknowledged as part of it');
	expect(text).toContain('can never use a cloud model');
});

test('FAQ does not claim the transcript can never be kept (review sweep, round 2)', () => {
	/** Round-2 review finding: this FAQ entry carried the identical false absolute already
	 *  removed from HowDataProtected.svelte — "There is no way to make the app keep more."
	 *  sign() (activities.py) keeps the SessionRecording when the resolved retain_transcript
	 *  decision is true; the workspace default (models.py) is merely False, not a hard rule. */
	const { container } = render(Faq);
	const text = container.textContent ?? '';
	expect(text).not.toContain('no way to make the app keep');
	expect(text).toContain('keep the transcript instead');
});

test('How-do-I covers recording a session', () => {
	const { container } = render(HowDoI);
	const text = container.textContent ?? '';
	expect(text).toContain('record a session');
});

test('How-do-I does not present the sign-time transcript purge as an absolute (review sweep, round 2)', () => {
	const { container } = render(HowDoI);
	const text = container.textContent ?? '';
	expect(text).not.toContain('the transcript is included and is deleted when you sign');
	expect(text).toContain('choose to keep it instead');
});
