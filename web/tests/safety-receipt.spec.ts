// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect, type Page } from '@playwright/test';
import type { SafetyView } from '../src/lib/api/activities';

// The trust receipt's safety line (M1c, FR-SAFE-7) — the five `safety.receipt_state`
// values, driven by the API's `safety` object exactly the way `facts-pill.spec.ts`
// drives `verification`: mock `/api/clients` + `/api/activities*` with `page.route`,
// drive the real capture -> generate UI, and answer `GET /api/activities/:id` with a
// canned `safety` object so the whole suite is deterministic and needs no
// backend/gateway/Ollama/model-pass. The real `TrustReceipt`/`NoteView` code under
// test is exercised end to end; only the network boundary is faked.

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
		identifier: 'E2E-SAFETY-RECEIPT',
		name: 'Sasha Ito',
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
	safety: SafetyView | null;
	format: string;
	minimum_inference_tier: number;
	created_at: string;
	updated_at: string;
}

const NOTE = ['**Problem**', 'Client reports anxiety about an upcoming deadline.'].join('\n');

/**
 * Wires up the same minimal client/activity mock as `facts-pill.spec.ts`, except
 * `GET /api/activities/:id` always answers with `safety` fixed to `canned` — real
 * generation and a real safety scan never need to happen for this suite to
 * exercise the receipt-safety line's rendering.
 */
async function mockClientAndActivity(page: Page, canned: SafetyView | null) {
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
				safety: null,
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

	// GET (re-fetch, incl. `NoteView`'s post-generation `refreshSafety`) / PUT
	// (autosave) on the single-resource endpoint. Only the GET response carries
	// `safety` — mirrors the real API, where `assemble_safety` only runs in the
	// `GET /activities/{id}` handler.
	await page.route('**/api/activities/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await route.fulfill({ json: { ...a, safety: canned } });
		} else if (req.method() === 'PUT') {
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: { ...a, safety: canned } });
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

test('none: no safety-relevant content detected — calm, never a certainty green', async ({ page }) => {
	const canned: SafetyView = {
		receipt_state: 'none',
		scan_incomplete: false,
		counts: { total: 0, acknowledged: 0, not_in_note: 0 },
		detections: []
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const safety = page.getByTestId('receipt-safety');
	await expect(safety).toHaveAttribute('data-state', 'none');
	await expect(safety).toContainText('No safety-relevant content detected in the source.');

	// Grey ≠ green (ADR-0005): "none" must never read as a triumphant, certainty-
	// implying green check — same discipline as the facts pill's grey state.
	await expect(safety).not.toHaveClass(/text-sage\b/);
	await expect(safety.locator('svg').first()).not.toHaveClass(/lucide-check\b/);
	await expect(safety.locator('svg').first()).not.toHaveClass(/lucide-shield-check/);
	await expect(safety.locator('svg').first()).toHaveClass(/lucide-circle-dashed/);
});

test('reviewed: detections found and all acknowledged', async ({ page }) => {
	const canned: SafetyView = {
		receipt_state: 'reviewed',
		scan_incomplete: false,
		counts: { total: 2, acknowledged: 2, not_in_note: 0 },
		detections: [
			{
				id: crypto.randomUUID(),
				category: 'self_harm',
				span_text: 'I sometimes think about hurting myself',
				in_note: true,
				acknowledged: true
			},
			{
				id: crypto.randomUUID(),
				category: 'abuse_disclosure',
				span_text: 'my partner has hit me before',
				in_note: true,
				acknowledged: true
			}
		]
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const safety = page.getByTestId('receipt-safety');
	await expect(safety).toHaveAttribute('data-state', 'reviewed');
	await expect(safety).toContainText('2 safety-relevant statements detected — reviewed and captured.');
	await expect(safety).toHaveClass(/text-sage\b/);
	await expect(safety.locator('svg').first()).toHaveClass(/lucide-shield-check/);
});

test('needs-review: unacknowledged detections — serious but not alarming', async ({ page }) => {
	const canned: SafetyView = {
		receipt_state: 'needs-review',
		scan_incomplete: false,
		counts: { total: 1, acknowledged: 0, not_in_note: 1 },
		detections: [
			{
				id: crypto.randomUUID(),
				category: 'suicidal_ideation',
				span_text: "I've thought about ending it",
				in_note: false,
				acknowledged: false
			}
		]
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const safety = page.getByTestId('receipt-safety');
	await expect(safety).toHaveAttribute('data-state', 'needs-review');
	await expect(safety).toContainText('1 safety-relevant statement needs your review.');

	// Ochre (calm-serious), not terracotta (alarm) and not sage (certainty green).
	await expect(safety).toHaveClass(/text-ochre\b/);
	await expect(safety).not.toHaveClass(/text-terracotta\b/);
	await expect(safety).not.toHaveClass(/text-sage\b/);
	await expect(safety.locator('svg').first()).toHaveClass(/lucide-triangle-alert/);
});

test('incomplete: scan partly unavailable — neutral, not a reassuring none', async ({ page }) => {
	const canned: SafetyView = {
		receipt_state: 'incomplete',
		scan_incomplete: true,
		counts: { total: 0, acknowledged: 0, not_in_note: 0 },
		detections: []
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const safety = page.getByTestId('receipt-safety');
	await expect(safety).toHaveAttribute('data-state', 'incomplete');
	await expect(safety).toContainText('Safety scan partly unavailable — review the session manually.');
	await expect(safety).not.toHaveClass(/text-sage\b/);
	await expect(safety.locator('svg').first()).toHaveClass(/lucide-clock/);
});

// Retention slice 1 fix-round: `not-checked` is `amend`'s "no source to scan" state
// (`scan_status == "not_run"`, `app/activities.py::amend`) — a DIFFERENT fact from
// `incomplete` (the model pass failed) and from `none` (the scan ran and found nothing).
// Before this fix it fell through to `none`'s copy, i.e. a scan that never ran reported as
// one that came back clean.
test('not-checked: amend had no source to scan — its own state, never the "none" copy', async ({ page }) => {
	const canned: SafetyView = {
		receipt_state: 'not-checked',
		scan_incomplete: false,
		counts: { total: 0, acknowledged: 0, not_in_note: 0 },
		detections: []
	};
	const client = await mockClientAndActivity(page, canned);
	await generateAndOpenReceipt(page, client);

	const safety = page.getByTestId('receipt-safety');
	await expect(safety).toHaveAttribute('data-state', 'not-checked');
	await expect(safety).toContainText("This amendment wasn't checked against the original session material.");
	await expect(safety).not.toContainText('No safety-relevant content detected in the source.');
	await expect(safety).not.toHaveClass(/text-sage\b/);
	await expect(safety.locator('svg').first()).toHaveClass(/lucide-clock/);
});
