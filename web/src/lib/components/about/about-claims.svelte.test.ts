// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * /about claims, checked against the SYSTEM rather than against themselves.
 *
 * WHY THIS FILE EXISTS. Every other /about test asserts that a sentence renders
 * (`expect(text).toContain('The audio never goes to the cloud')`). Those tests break when
 * someone edits the prose and stay green when someone changes the product out from under it
 * — which is backwards, and is the exact shape that let a false claim live on this page for
 * a full slice defended by a passing test. A page whose entire purpose is to be TRUE to a
 * privacy-vigilant reader deserves tests that fail when it stops being true.
 *
 * So each test here ties a checkable /about promise to the constant, control or enum the
 * product actually runs on. Nothing here asserts wording for its own sake; where a string
 * appears, it is the anchor being compared across two places that must agree.
 *
 * Not everything on the page can be checked this way. The firewall's identifier classes live
 * in Python (`services/gateway/app/anonymization/`) and are gated there by the leak corpus;
 * `svelte`-side we can only prevent the page from re-acquiring a completeness claim that no
 * NER system can honour. That last one is a real guard: it is the claim we just retired.
 */

import { render } from '@testing-library/svelte';
import { expect, test, vi } from 'vitest';

import { CONSENT_TEMPLATE, CONSENT_TEMPLATE_VERSION } from '$lib/consent';
import ModelPicker from '$lib/components/ModelPicker.svelte';
import { settings } from '$lib/stores/settings.svelte';
import HowDataProtected from './HowDataProtected.svelte';
import { DOCS } from './docs';

vi.mock('$lib/api/status', () => ({ getStatus: vi.fn().mockResolvedValue({ phiEncryptionAtRest: false }) }));

const CLOUD_CATALOG = [
	{ provider: 'local', available: true, models: [{ id: 'gemma4:12b-mlx' }, { id: 'qwen3:8b' }] },
	{ provider: 'ollama_cloud', available: true, models: [{ id: 'glm-5.2:cloud' }] },
	{ provider: 'anthropic', available: true, models: [{ id: 'claude-sonnet-5' }] }
];

function withCatalog<T>(fn: () => T): T {
	const original = settings.discovered;
	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	(settings as any).discovered = CLOUD_CATALOG;
	try {
		return fn();
	} finally {
		// eslint-disable-next-line @typescript-eslint/no-explicit-any
		(settings as any).discovered = original;
	}
}

// ── "Notes built from a recording can't even use cloud models" ──────────────────────────
//
// The privacy doc states this as a fact about the product, not as an intention. The control
// that has to make it true is ModelPicker's `cloudDisabled`. Asserting the sentence renders
// would pass just as happily on a build where every cloud model was selectable.

test('the cloud-denial promise holds in the real control, not just on the page', () => {
	const { container } = withCatalog(() =>
		render(ModelPicker, { props: { value: 'gemma4:12b-mlx', cloudDisabled: true } })
	);
	const options = Array.from(container.querySelectorAll('option'));
	expect(options.length).toBeGreaterThan(0);

	const cloud = options.filter((o) => /:cloud$|^claude-/.test(o.getAttribute('value') ?? ''));
	const local = options.filter((o) => !/:cloud$|^claude-/.test(o.getAttribute('value') ?? ''));

	expect(cloud.length).toBeGreaterThan(0); // the fixture must actually exercise the branch
	expect(cloud.every((o) => (o as HTMLOptionElement).disabled)).toBe(true);
	// ...and the denial is scoped: her local models stay available, or the note is unwritable
	expect(local.some((o) => !(o as HTMLOptionElement).disabled)).toBe(true);
});

test('without the recording flag the same picker DOES offer cloud models', () => {
	// Proves the test above is measuring `cloudDisabled` and not a catalog that never had
	// a selectable cloud entry — the vacuous-pass this whole file exists to avoid.
	const { container } = withCatalog(() =>
		render(ModelPicker, { props: { value: 'gemma4:12b-mlx', cloudDisabled: false } })
	);
	const cloud = Array.from(container.querySelectorAll('option')).filter((o) =>
		/:cloud$|^claude-/.test(o.getAttribute('value') ?? '')
	);
	expect(cloud.length).toBeGreaterThan(0);
	expect(cloud.some((o) => !(o as HTMLOptionElement).disabled)).toBe(true);
});

// ── what /about says her client was told must match what her client is ACTUALLY told ────
//
// /about describes the consent conversation to the THERAPIST. The script the CLIENT hears is
// CONSENT_TEMPLATE. These are two texts in two files that must not drift: if the script were
// reworded to drop a promise, /about would go on describing a conversation that no longer
// happens, and neither file's own tests would notice.

test('every commitment /about attributes to the consent script is really in the script', () => {
	const promises = [
		/never sent to anyone else or to the cloud/i,  // "The audio never goes to the cloud"
		/deleted as soon as/i,                          // "deleted the moment you approve"
		/you can say no/i,                              // "No recording without consent"
		/withdraw this consent at any time/i            // consent is revocable
	];
	for (const promise of promises) {
		expect(CONSENT_TEMPLATE).toMatch(promise);
	}
});

test('the attestation records WHICH consent language was used, as /about claims', () => {
	// /about: "the app records your attestation (how consent was given, when, and which
	// consent language you used)". That last clause is only true if a version identifier
	// exists to stamp. A blank or missing version would make the sentence false.
	expect(CONSENT_TEMPLATE_VERSION).toMatch(/^\d{4}-\d{2}-\d{2}/);
	expect(CONSENT_TEMPLATE.trim().length).toBeGreaterThan(0);
});

// ── the retired completeness claim must not come back ───────────────────────────────────

test('the privacy doc makes no completeness claim about de-identification', () => {
	/** Retired 2026-08-04. The page claimed the firewall replaces "every name and
	 *  identifier"; measured against the real analyzer, street addresses, postal codes and
	 *  licence plates were egressing verbatim. Recall is much better now and still cannot be
	 *  complete — no NER/regex system can promise this — so the claim must not return in any
	 *  phrasing. Enumerate what it looks for and point at the receipt instead. */
	const text = render(HowDataProtected).container.textContent ?? '';
	expect(text).not.toMatch(/every (name|identifier|piece of|detail)/i);
	expect(text).not.toMatch(/all (names|identifiers) (are|is) (replaced|removed)/i);
	// and the honest replacement is present: a concrete list, plus the check she can run
	expect(text).toMatch(/addresses/i);
	expect(text).toMatch(/What the AI saw/i);
});

// ── the doc registry is the nav, not a parallel list ────────────────────────────────────

test('the docs the shell can render are exactly the docs the registry declares', () => {
	// Guards the drift where a doc is added to one and not the other, leaving a nav entry
	// that renders nothing (or a page nothing links to).
	expect(DOCS.length).toBeGreaterThan(0);
	for (const doc of DOCS) {
		expect(doc.slug).toMatch(/^[a-z0-9-]+$/);
		expect(typeof doc.title).toBe('string');
		expect(doc.title.length).toBeGreaterThan(0);
	}
	expect(new Set(DOCS.map((d) => d.slug)).size).toBe(DOCS.length);
});

// ── the single-client bound on consent (2026-08-04) ─────────────────────────────────────
//
// Recording is gated on `active_consent(client_id)` — the standing consent of the ONE client
// whose file the activity belongs to — and nothing in the model can express a second
// participant. A couples session therefore records another person's voice with no record that
// they agreed, and CONSENT_TEMPLATE is singular throughout, so what was read aloud does not
// cover them. The capability is deferred to a later version; the disclosure is not.

test('/about discloses that consent covers one client only', () => {
	const text = render(HowDataProtected).container.textContent ?? '';
	expect(text).toMatch(/one client at a time/i);
	expect(text).toMatch(/no way to log their consent yet/i);
	expect(text).toMatch(/outside the app/i);
});

test('the disclosure is true: the consent script itself addresses a single person', () => {
	// The half that keeps it honest. The script the CLIENT hears is written for one listener —
	// "your session note", "your care". If it is ever rewritten to address a room, this fails and
	// points at the /about sentence that has just become stale.
	expect(CONSENT_TEMPLATE).toMatch(/your session note/i);
	expect(CONSENT_TEMPLATE).toMatch(/your care/i);
	expect(CONSENT_TEMPLATE).not.toMatch(/everyone|both of you|each of you|all of you/i);
});
