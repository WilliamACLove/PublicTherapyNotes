// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, screen, waitFor, fireEvent } from '@testing-library/svelte';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import Page from './+page.svelte';
import { settings } from '$lib/stores/settings.svelte';
import {
	getRetentionDefaults,
	setRetentionDefaults,
	type RetentionDefaults
} from '$lib/api/retention';

vi.mock('$lib/api/retention', () => ({
	getRetentionDefaults: vi.fn(async () => ({
		retain_therapist_source: true,
		retain_transcript: false
	})),
	setRetentionDefaults: vi.fn(async (patch: Record<string, boolean>) => ({
		retain_therapist_source: true,
		retain_transcript: false,
		...patch
	}))
}));

function switchButton(container: HTMLElement) {
	return container.querySelector('button[role="switch"]') as HTMLButtonElement;
}

describe('settings — session source retention', () => {
	beforeEach(() => vi.clearAllMocks());

	it('renders both source controls with the shipped defaults', async () => {
		render(Page);
		await waitFor(() => {
			expect(screen.getByTestId('retention-therapist-source')).toBeTruthy();
			expect(screen.getByTestId('retention-transcript')).toBeTruthy();
		});
	});

	it('shows a loading state before the GET resolves, not an indistinguishable empty section', async () => {
		render(Page);
		// Immediately after render, before the mocked GET's microtask has resolved.
		expect(screen.getByTestId('retention-loading')).toBeTruthy();
		await waitFor(() => {
			expect(screen.queryByTestId('retention-loading')).toBeNull();
			expect(screen.getByTestId('retention-therapist-source')).toBeTruthy();
		});
	});

	it('states the amend cost at the toggle, not somewhere else', async () => {
		render(Page);
		const section = await screen.findByTestId('retention-section');
		expect(section.textContent).toMatch(/amend/i);
	});

	// Fix wave, Important 1 (sibling): this paragraph promised the check as a flat fact. It is a
	// workspace DEFAULT and cannot know which note she will amend — a note taken from a session
	// recording is never checkable however this switch is set (`amend_checkable`,
	// api/app/retention.py) — so the promise is scoped, no cause is named, and the note itself is
	// where the actual answer lives. Full-string equality, never a partial match: the copy is the
	// deliverable, and text wrapped across source lines carries its whitespace into the DOM.
	it('scopes the amend cost instead of promising a check it cannot guarantee', async () => {
		render(Page);
		const p = await screen.findByTestId('retention-amend-cost');
		expect(p.textContent?.trim()).toBe(
			"Keeping your own notes is what lets the app check a later amendment against what you originally wrote, on the notes where that check is possible at all. Without them an amendment can still be made — it just can't be checked, and the note will say so. Each note tells you where it stands before you amend it."
		);
	});

	it('never claims the material stays on this computer, or an unqualified never-sent-anywhere claim', async () => {
		render(Page);
		const section = await screen.findByTestId('retention-section');
		// Custody framing, not location framing — false on the LAN.
		expect(section.textContent).not.toMatch(/never leaves your computer/i);
		expect(section.textContent).not.toMatch(/stays on your computer/i);
		expect(section.textContent).toMatch(/equipment you control/i);
		// An unqualified "never sent anywhere" claim is false: a cloud model receives a
		// de-identified copy of activity.inputs["text"] to draft the note. Only a claim scoped to
		// "no ADDITIONAL transmission from keeping it" is true.
		expect(section.textContent).not.toMatch(/never sent anywhere else/i);
		expect(section.textContent).not.toMatch(/it is never sent anywhere/i);
	});

	it('does not describe the server-backed section as device-only', async () => {
		render(Page);
		const section = await screen.findByTestId('retention-section');
		expect(section.textContent).toMatch(/account/i);
	});

	it('pins the page subtitle: correct sign-time timing, no blanket device-only claim', async () => {
		render(Page);
		const subtitle = await screen.findByTestId('settings-subtitle');
		// Retention takes effect at the NEXT sign, including a note already open right now —
		// "nothing here changes a note already in progress" would be false for this setting.
		expect(subtitle.textContent).toMatch(/apply to every note you sign from now on/i);
		expect(subtitle.textContent).not.toMatch(/saved on this device only/i);
		expect(subtitle.textContent).toMatch(/account/i);
	});

	it('reverts the switch and reports an error when the save fails, never showing an unsaved state as saved', async () => {
		vi.mocked(setRetentionDefaults).mockRejectedValueOnce(new Error('network down'));
		render(Page);
		const toggle = await screen.findByTestId('retention-therapist-source');
		const button = switchButton(toggle);
		expect(button.getAttribute('data-state')).toBe('checked'); // shipped default: true

		await fireEvent.click(button);

		await waitFor(() => {
			expect(screen.getByTestId('retention-error')).toBeTruthy();
		});
		// The click optimistically flips the switch's own internal state before the rejected
		// save resolves; once it does, the true (unchanged) server value must win back.
		await waitFor(() => {
			expect(button.getAttribute('data-state')).toBe('checked');
		});
	});

	it('the error is announced to a screen reader (role="alert")', async () => {
		vi.mocked(setRetentionDefaults).mockRejectedValueOnce(new Error('network down'));
		render(Page);
		const toggle = await screen.findByTestId('retention-therapist-source');
		await fireEvent.click(switchButton(toggle));
		const alert = await screen.findByRole('alert');
		expect(alert).toBe(screen.getByTestId('retention-error'));
	});

	it('disables both switches while a save is in flight, so a second click cannot race the first', async () => {
		let resolveFirst!: (v: RetentionDefaults) => void;
		const pending = new Promise<RetentionDefaults>((res) => {
			resolveFirst = res;
		});
		vi.mocked(setRetentionDefaults).mockReturnValueOnce(pending);

		render(Page);
		const therapistButton = switchButton(await screen.findByTestId('retention-therapist-source'));
		const transcriptButton = switchButton(await screen.findByTestId('retention-transcript'));

		await fireEvent.click(therapistButton);

		// Still in flight: both switches must be unclickable, not just the one being dragged —
		// setting both toggles on first visit is the ordinary flow, and the second click must not
		// be allowed to start a second, concurrent PUT while the first is unresolved.
		expect(therapistButton.disabled).toBe(true);
		expect(transcriptButton.disabled).toBe(true);

		await fireEvent.click(transcriptButton); // must be a no-op: the button is disabled
		expect(setRetentionDefaults).toHaveBeenCalledTimes(1);

		resolveFirst({ retain_therapist_source: false, retain_transcript: false });
		await waitFor(() => {
			expect(therapistButton.disabled).toBe(false);
			expect(transcriptButton.disabled).toBe(false);
		});
	});

	it('a second click fired while the first is still in flight cannot land as its own request — closes both the out-of-order-response race and the stale-snapshot-revert race', async () => {
		// Both start true so a real (unswallowed) second click would be visibly distinguishable
		// from a click that never took effect.
		vi.mocked(getRetentionDefaults).mockResolvedValueOnce({
			retain_therapist_source: true,
			retain_transcript: true
		});
		let resolveFirst!: (v: RetentionDefaults) => void;
		const pending = new Promise<RetentionDefaults>((res) => {
			resolveFirst = res;
		});
		vi.mocked(setRetentionDefaults).mockReturnValueOnce(pending);

		render(Page);
		const therapistButton = switchButton(await screen.findByTestId('retention-therapist-source'));
		const transcriptButton = switchButton(await screen.findByTestId('retention-transcript'));
		await waitFor(() => expect(therapistButton.getAttribute('data-state')).toBe('checked'));

		// Click A (turn "keep my own notes" off) — its PUT never resolves during this test until
		// `resolveFirst` is called below.
		await fireEvent.click(therapistButton);
		// Click B, fired before A's response ever arrives — the ordinary "set both toggles on
		// first visit" flow. Without serializing, this either (a) starts a second concurrent PUT
		// whose response could overwrite A's, or (b) is read by B's handler as a stale
		// pre-A snapshot to revert to if B's own save later failed. The switch being disabled
		// while A is in flight must make this click a no-op.
		await fireEvent.click(transcriptButton);

		resolveFirst({ retain_therapist_source: false, retain_transcript: true });
		await waitFor(() => expect(therapistButton.getAttribute('data-state')).toBe('unchecked'));

		// Transcript must still read the server's real, untouched value (true) — not flipped by a
		// swallowed click (which would prove the out-of-order-response race is open), and only one
		// PUT must ever have been sent (which would prove the stale-snapshot-revert race is open,
		// since that race requires a second in-flight request to exist at all).
		expect(transcriptButton.getAttribute('data-state')).toBe('checked');
		expect(setRetentionDefaults).toHaveBeenCalledTimes(1);
	});
});

describe('settings — where provider keys live', () => {
	beforeEach(() => vi.clearAllMocks());

	// This line claimed the keys sat "on this device" until 2026-07-31. That was false on a
	// LAN/appliance deployment (they live in the gateway's encrypted store on the server) AND
	// it contradicted the page's own subtitle ~100 lines above, which already says provider
	// keys "are saved to your account instead". Full-string equality: a partial match cannot
	// see a defect in the second half of a sentence.
	it('states the account as the home of a persisted key, never a location', async () => {
		settings.credentialPersistence = true;
		try {
			render(Page);
			const line = await screen.findByTestId('provider-keys-persistence');
			expect(line.textContent?.trim()).toBe(
				'Your keys are saved to your account, encrypted, on equipment you control — they persist across restarts.'
			);
		} finally {
			settings.credentialPersistence = false;
		}
	});
});
