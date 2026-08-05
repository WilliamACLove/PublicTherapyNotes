// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect, type Page } from '@playwright/test';
import type { VerificationView } from '../src/lib/api/activities';

// ADR-0005's four-state trust pill + citation ledger, driven by the API's
// `verification` object. This mirrors the harness in `happy-path.spec.ts`
// (mock `/api/clients` + `/api/activities*` with `page.route`, drive the
// real capture -> generate UI) but — deliberately, per this task's brief —
// doesn't drive a real local-model generation to get there. Instead each
// test's mocked `GET /api/activities/:id` returns a canned `verification`
// object for one of the four states, so the whole suite is deterministic
// and needs no backend/gateway/Ollama. `NoteView`'s `refreshVerification`
// fetches that GET as soon as the (mocked, instant) stream finishes, so the
// real component code under test is exercised end to end, only the network
// boundary is faked.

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
		identifier: 'E2E-FACTS',
		name: 'Riley Nguyen',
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

const NOTE = ['**Problem**', 'Client reports anxiety about an upcoming deadline.'].join('\n');

/**
 * Wires up the same minimal client/activity mock as `happy-path.spec.ts`'s
 * capture test, except `GET /api/activities/:id` always answers with
 * `verification` fixed to `canned` — real generation never needs to happen
 * for this suite to exercise the pill + ledger rendering.
 */
async function mockClientAndActivity(page: Page, canned: VerificationView | null) {
	const client = makeClient();
	const activities: FakeActivity[] = [];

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

	// GET (re-fetch, incl. `NoteView`'s post-generation `refreshVerification`)
	// / PUT (autosave) on the single-resource endpoint. Only the GET response
	// carries `verification` — mirrors the real API, where `assemble_verification`
	// only runs in the `GET /activities/{id}` handler.
	await page.route('**/api/activities/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await route.fulfill({ json: { ...a, verification: canned } });
		} else if (req.method() === 'PUT') {
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: { ...a, verification: canned } });
		} else {
			await route.continue();
		}
	});

	return client;
}

async function generateAndOpenReceipt(page: Page, client: FakeClient) {
	await page.goto('/');
	await page.getByTestId('client-list-item').filter({ hasText: client.identifier }).click();

	const captureText = page.getByTestId('capture-text');
	await expect(captureText).toBeVisible();
	await captureText.fill('Client came in reporting anxiety about an upcoming deadline.');
	await page.getByTestId('generate-button').click();

	await expect(page.getByTestId('note-view')).toBeVisible();
	await expect(page.getByTestId('note-generating')).not.toBeAttached();

	await page.getByTestId('trust-receipt').locator('summary').click();
}

test('green: every claim verified verbatim against this session', async ({ page }) => {
	const canned: VerificationView = {
		pill_state: 'green',
		counts: { total: 1, verified: 1, partial: 0, unverified: 0 },
		attributions: [
			{
				claim_text: 'I feel anxious about the deadline',
				source_ref: 'This session',
				stage: 'exact',
				result: 'verified',
				confidence: '1.00'
			}
		]
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const facts = page.getByTestId('receipt-facts');
	await expect(facts).toHaveAttribute('data-state', 'verified');
	await expect(facts).toContainText('Every client statement checked');
	await expect(facts).toHaveClass(/text-sage/);
	await expect(facts.locator('svg').first()).toHaveClass(/lucide-check/);

	const rows = page.getByTestId('ledger-row');
	await expect(rows).toHaveCount(1);
	await expect(rows.first()).toHaveAttribute('data-result', 'verified');
	await expect(rows.first().getByTestId('ledger-method')).toHaveText('EXACT');
	await expect(rows.first().getByTestId('ledger-source')).toHaveText('This session');
	await expect(rows.first()).toContainText('I feel anxious about the deadline');
});

test('yellow: supported in substance, not word-for-word', async ({ page }) => {
	const canned: VerificationView = {
		pill_state: 'yellow',
		counts: { total: 1, verified: 0, partial: 1, unverified: 0 },
		attributions: [
			{
				claim_text: 'client has struggled with sleep for months',
				source_ref: 'Prior note 2026-06-15',
				stage: 'tolerant',
				result: 'partial',
				confidence: '0.95'
			}
		]
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const facts = page.getByTestId('receipt-facts');
	await expect(facts).toHaveAttribute('data-state', 'supported');
	await expect(facts).toContainText('Backed in substance, not word-for-word');
	await expect(facts).not.toHaveClass(/text-sage\b/);
	await expect(facts.locator('svg').first()).not.toHaveClass(/lucide-check\b/);

	const rows = page.getByTestId('ledger-row');
	await expect(rows).toHaveCount(1);
	await expect(rows.first()).toHaveAttribute('data-result', 'partial');
	await expect(rows.first().getByTestId('ledger-method')).toHaveText('TOLERANT · 95%');
	await expect(rows.first().getByTestId('ledger-source')).toHaveText('Prior note 2026-06-15');
});

test('red: a statement could not be confirmed', async ({ page }) => {
	const canned: VerificationView = {
		pill_state: 'red',
		counts: { total: 2, verified: 1, partial: 0, unverified: 1 },
		attributions: [
			{
				claim_text: 'I feel anxious about the deadline',
				source_ref: 'This session',
				stage: 'exact',
				result: 'verified',
				confidence: '1.00'
			},
			{
				claim_text: 'I have never missed a session in ten years',
				source_ref: null,
				stage: 'judge',
				result: 'unverified',
				confidence: 'medium'
			}
		]
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const facts = page.getByTestId('receipt-facts');
	await expect(facts).toHaveAttribute('data-state', 'needs-review');
	await expect(facts).toContainText("A statement couldn't be confirmed");
	await expect(facts).toHaveClass(/text-terracotta/);

	const rows = page.getByTestId('ledger-row');
	await expect(rows).toHaveCount(2);
	const unverifiedRow = rows.filter({ hasText: 'ten years' });
	await expect(unverifiedRow).toHaveAttribute('data-result', 'unverified');
	// JUDGE stage's confidence is a categorical label from the backend
	// (`quotation_verification.confidence` is a string, not a number) — it must
	// render as the raw label, and must NEVER produce "JUDGE · NaN%".
	const judgeMethod = unverifiedRow.getByTestId('ledger-method');
	await expect(judgeMethod).toHaveText('JUDGE · medium');
	await expect(judgeMethod).not.toContainText('NaN');
	await expect(unverifiedRow.getByTestId('ledger-source')).toContainText('not in record');
});

test('grey: no attributed claims — never rendered as green', async ({ page }) => {
	const canned: VerificationView = {
		pill_state: 'grey',
		counts: { total: 0, verified: 0, partial: 0, unverified: 0 },
		attributions: []
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const facts = page.getByTestId('receipt-facts');
	await expect(facts).toHaveAttribute('data-state', 'none');
	await expect(facts).toContainText('This note makes no attributed claims');

	// Grey ≠ green (ADR-0005): neither the sage color class nor the green
	// check icon may appear on the grey pill.
	await expect(facts).not.toHaveClass(/text-sage\b/);
	await expect(facts.locator('svg').first()).not.toHaveClass(/lucide-check\b/);
	await expect(facts.locator('svg').first()).toHaveClass(/lucide-circle-dashed/);

	await expect(page.getByTestId('ledger-row')).toHaveCount(0);
	await expect(page.getByTestId('citation-ledger')).not.toBeAttached();
});
