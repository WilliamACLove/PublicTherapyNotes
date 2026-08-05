// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect, type Page } from '@playwright/test';
import type { VerificationView } from '../src/lib/api/activities';

// Inline uncertainty marks (FR-GEN-9): a review-only overlay `NoteView`
// paints behind the editable textarea for every non-`verified` attribution
// in the same `verification` object Task 10 wired up. Harness mirrors
// `facts-pill.spec.ts` — mock `/api/clients` + `/api/activities*` with
// `page.route`, drive the real capture -> generate UI, never a live
// generation — so this suite stays deterministic and needs no
// backend/gateway/Ollama. The critical assertion (FR-GEN-9) is that the
// autosave `PUT` body — the thing that becomes the signed export — never
// contains mark markup, no matter what the screen renders.
//
// The marks themselves are *visual review flags only* (which spans need a
// second look), not an interactive hover affordance — `NoteView`'s
// `pointer-events-none` backdrop sits under an opaque, full-note textarea,
// so a `title`/tooltip on a mark span can never actually surface on hover.
// The per-claim rationale (method + source, or "not in record") is instead
// surfaced in the citation ledger (`TrustReceipt`'s `citation-ledger`),
// which is genuinely reachable on expand — see the last test below, which
// documents that split rather than asserting a hover tooltip that would
// never fire in the real DOM.

interface FakeClient {
	id: string;
	identifier: string;
	name: string;
	gender: string;
	date_of_birth: string | null;
	start_of_care: string | null;
	presenting_concerns: string;
	relevant_history: string;
	presenting_symptoms: string;
	insurance_diagnosis: string;
	strengths: string;
	obstacles: string;
	long_term_goals: string;
	short_term_goals: string;
	cultural_factors: string;
	risk_assessment: string;
	additional_notes: string;
	created_at: string;
	updated_at: string;
}

function makeClient(): FakeClient {
	const now = new Date().toISOString();
	return {
		id: crypto.randomUUID(),
		identifier: 'E2E-MARKS',
		name: 'Jordan Ellis',
		gender: '',
		date_of_birth: null,
		start_of_care: null,
		presenting_concerns: '',
		relevant_history: '',
		presenting_symptoms: '',
		insurance_diagnosis: '',
		strengths: '',
		obstacles: '',
		long_term_goals: '',
		short_term_goals: '',
		cultural_factors: '',
		risk_assessment: '',
		additional_notes: '',
		created_at: now,
		updated_at: now
	};
}

interface FakeActivity {
	id: string;
	client_id: string;
	type: string;
	status: 'draft' | 'signed' | 'amended';
	inputs: Record<string, unknown>;
	ai_draft: string | null;
	final_content: string | null;
	provenance: Record<string, unknown> | null;
	verification: VerificationView | null;
	format: string;
	minimum_inference_tier: number;
	created_at: string;
	updated_at: string;
}

const VERIFIED_CLAIM = 'I feel anxious about the deadline';
const UNVERIFIED_CLAIM = 'I have never missed a session in ten years';
const PARTIAL_CLAIM = 'client has struggled with sleep for months';

const NOTE = [
	'**Problem**',
	`Client reports: ${VERIFIED_CLAIM}. Client states ${UNVERIFIED_CLAIM}.`,
	'**History**',
	`Per prior notes, ${PARTIAL_CLAIM}.`
].join('\n');

const CANNED: VerificationView = {
	pill_state: 'red',
	counts: { total: 3, verified: 1, partial: 1, unverified: 1 },
	attributions: [
		{
			claim_text: VERIFIED_CLAIM,
			source_ref: 'This session',
			stage: 'exact',
			result: 'verified',
			confidence: null
		},
		{
			claim_text: UNVERIFIED_CLAIM,
			source_ref: null,
			stage: 'judge',
			result: 'unverified',
			confidence: 'low'
		},
		{
			claim_text: PARTIAL_CLAIM,
			source_ref: 'Profile: Relevant history',
			stage: 'tolerant',
			result: 'partial',
			confidence: '0.81'
		}
	]
};

/**
 * Same wiring as `facts-pill.spec.ts`'s harness — a mocked create/generate
 * plus a `GET`/`PUT` handler on the single-resource endpoint that always
 * answers with `CANNED` verification — except this suite also records every
 * `PUT` body it sees, so a test can assert on exactly what would have been
 * persisted (and, on sign, become the exported note).
 */
async function mockClientAndActivity(page: Page): Promise<{ client: FakeClient; putBodies: string[] }> {
	const client = makeClient();
	const activities: FakeActivity[] = [];
	const putBodies: string[] = [];

	await page.route('**/api/clients', async (route) => {
		if (route.request().method() === 'GET') {
			await route.fulfill({ json: [client] });
		} else {
			await route.continue();
		}
	});

	await page.route('**/api/activities', async (route) => {
		const req = route.request();
		if (req.method() === 'POST') {
			const body = req.postDataJSON();
			const now = new Date().toISOString();
			const created: FakeActivity = {
				id: crypto.randomUUID(),
				client_id: body.client_id,
				type: body.type,
				status: 'draft',
				inputs: body.inputs,
				ai_draft: null,
				final_content: null,
				provenance: null,
				verification: null,
				format: body.format,
				minimum_inference_tier: 1,
				created_at: now,
				updated_at: now
			};
			activities.push(created);
			await route.fulfill({ status: 201, json: created });
		} else {
			await route.continue();
		}
	});

	await page.route('**/api/activities/*/generate', async (route) => {
		const id = new URL(route.request().url()).pathname.split('/').at(-2);
		const a = activities.find((x) => x.id === id);
		if (a) a.ai_draft = NOTE;
		await route.fulfill({
			contentType: 'application/x-ndjson',
			body: JSON.stringify({ type: 'chunk', text: NOTE }) + '\n'
		});
	});

	await page.route('**/api/activities/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await route.fulfill({ json: { ...a, verification: CANNED } });
		} else if (req.method() === 'PUT') {
			const raw = req.postData() ?? '';
			putBodies.push(raw);
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: { ...a, verification: CANNED } });
		} else {
			await route.continue();
		}
	});

	return { client, putBodies };
}

async function generate(page: Page, client: FakeClient) {
	await page.goto('/');
	await page.getByTestId('client-list-item').filter({ hasText: client.identifier }).click();

	const captureText = page.getByTestId('capture-text');
	await expect(captureText).toBeVisible();
	await captureText.fill('Client came in reporting anxiety about an upcoming deadline.');
	await page.getByTestId('generate-button').click();

	await expect(page.getByTestId('note-view')).toBeVisible();
	await expect(page.getByTestId('note-generating')).not.toBeAttached();
	await expect(page.getByTestId('note-editor')).toBeVisible();
	// `NoteView`'s post-generation `refreshVerification` fetch — wait for the
	// backdrop to reflect `CANNED` before asserting on marks.
	await expect(page.getByTestId('inline-mark')).toHaveCount(2);
}

test('unverified claim gets a red dashed review-flag mark', async ({ page }) => {
	const { client } = await mockClientAndActivity(page);
	await generate(page, client);

	const unverifiedMark = page.getByTestId('inline-mark').filter({ hasText: 'ten years' });
	await expect(unverifiedMark).toHaveAttribute('data-mark', 'unverified');
	await expect(unverifiedMark).toHaveClass(/border-terracotta/);
	await expect(unverifiedMark).toHaveClass(/border-dashed/);
	// No hover affordance: the backdrop is pointer-events-none under an
	// opaque, full-note textarea, so a `title` attribute could never
	// surface — asserting its absence keeps the suite honest about that.
	await expect(unverifiedMark).not.toHaveAttribute('title');
});

test('partial claim gets a yellow solid review-flag mark', async ({ page }) => {
	const { client } = await mockClientAndActivity(page);
	await generate(page, client);

	const partialMark = page.getByTestId('inline-mark').filter({ hasText: 'struggled with sleep' });
	await expect(partialMark).toHaveAttribute('data-mark', 'partial');
	await expect(partialMark).toHaveClass(/border-ochre/);
	await expect(partialMark).toHaveClass(/border-solid/);
	await expect(partialMark).not.toHaveAttribute('title');
});

test('verified claim is not marked', async ({ page }) => {
	const { client } = await mockClientAndActivity(page);
	await generate(page, client);

	// Exactly 2 marks total (unverified + partial) — the verified claim
	// contributes none, asserted both by count and by absence of a mark
	// spanning its text.
	await expect(page.getByTestId('inline-mark')).toHaveCount(2);
	const verifiedMark = page.getByTestId('inline-mark').filter({ hasText: 'anxious about the deadline' });
	await expect(verifiedMark).toHaveCount(0);
});

test('marks are overlay-only: the autosaved PUT body carries no mark markup', async ({ page }) => {
	const { client, putBodies } = await mockClientAndActivity(page);
	await generate(page, client);

	// Confirm the marks are actually on screen before trusting the negative
	// assertion below — otherwise "no markup in the PUT body" would be true
	// for the trivial (and wrong) reason that nothing was ever marked.
	await expect(page.getByTestId('inline-mark')).toHaveCount(2);

	const editor = page.getByTestId('note-editor');
	await editor.click();
	await editor.press('End');
	await editor.type(' Addendum.');

	// Flush the debounced autosave (blur, mirroring `flushSaveNow`), then
	// wait for the resulting PUT to land.
	await editor.blur();
	await expect
		.poll(() => putBodies.length, { message: 'waiting for the debounced autosave PUT' })
		.toBeGreaterThan(0);

	for (const raw of putBodies) {
		const parsed = JSON.parse(raw) as { final_content?: string };
		const finalContent = parsed.final_content ?? '';
		// No element/attribute markup, no mark-specific class names or
		// data-attrs, and the plain-text claims themselves are untouched
		// (still present verbatim, not wrapped or stripped).
		expect(finalContent).not.toContain('<span');
		expect(finalContent).not.toContain('data-mark');
		expect(finalContent).not.toContain('border-terracotta');
		expect(finalContent).not.toContain('border-ochre');
		expect(finalContent).toContain(UNVERIFIED_CLAIM);
		expect(finalContent).toContain(PARTIAL_CLAIM);
		expect(finalContent).toContain(VERIFIED_CLAIM);
	}
});

test('per-claim rationale for uncertain marks is surfaced in the citation ledger, not on the mark itself', async ({
	page
}) => {
	const { client } = await mockClientAndActivity(page);
	await generate(page, client);

	// Same `CANNED` verification object drives both the inline marks above
	// and this ledger — expanding the trust receipt is how a clinician
	// actually reaches the method/source rationale that a hover tooltip on
	// the mark itself never could (see the header comment on why).
	await page.getByTestId('trust-receipt').locator('summary').click();

	const ledger = page.getByTestId('citation-ledger');
	await expect(ledger).toBeVisible();

	const unverifiedRow = page.getByTestId('ledger-row').filter({ hasText: UNVERIFIED_CLAIM });
	await expect(unverifiedRow).toHaveAttribute('data-result', 'unverified');
	await expect(unverifiedRow.getByTestId('ledger-source')).toHaveText('unverified — not in record');

	const partialRow = page.getByTestId('ledger-row').filter({ hasText: PARTIAL_CLAIM });
	await expect(partialRow).toHaveAttribute('data-result', 'partial');
	await expect(partialRow.getByTestId('ledger-method')).toContainText('TOLERANT');
	await expect(partialRow.getByTestId('ledger-source')).toHaveText('Profile: Relevant history');
});
