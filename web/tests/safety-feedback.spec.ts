// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect, type Page } from '@playwright/test';
import type { SafetyDetectionView, SafetyView } from '../src/lib/api/activities';

// Therapist over-/under-call feedback (M1d.3): a write-only signal that rides alongside the
// existing acknowledge/sign flow — never gates it. Mirrors `safety-banner.spec.ts`'s mock
// shape (client/activities/generate/acknowledge routes) and adds the feedback-endpoint mock.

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
		identifier: 'E2E-SAFETY-FEEDBACK',
		name: 'Sam Rivera',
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
	verification: null;
	safety: SafetyView;
	format: string;
	minimum_inference_tier: number;
	created_at: string;
	updated_at: string;
}

const NOTE = ['**Problem**', 'Client reports increased distress this week.'].join('\n');
const SPAN_IN_NOTE = "I've been thinking about ending things";

function recomputeReceiptState(detections: SafetyDetectionView[]): SafetyView['receipt_state'] {
	if (detections.some((d) => !d.acknowledged)) return 'needs-review';
	if (detections.length > 0) return 'reviewed';
	return 'none';
}

function makeInitialSafety(): SafetyView {
	const detections: SafetyDetectionView[] = [
		{
			id: crypto.randomUUID(),
			category: 'suicidal_ideation',
			span_text: SPAN_IN_NOTE,
			in_note: true,
			acknowledged: false
		}
	];
	return {
		receipt_state: recomputeReceiptState(detections),
		scan_incomplete: false,
		counts: {
			total: detections.length,
			acknowledged: 0,
			not_in_note: 0
		},
		detections
	};
}

/** Same minimal client/activity mock as `safety-banner.spec.ts`, plus the feedback endpoint. */
async function mockClientAndActivity(page: Page, feedbackCalls: any[]) {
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
				safety: makeInitialSafety(),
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

	// The feedback endpoint under test (Task 2, `services/api/app/safety_feedback.py`) — this
	// spec only asserts what the request looks like, not any persisted state, so a bare 201 is
	// enough; the mutating routes below are what the UI's other, unrelated affordances need.
	await page.route('**/api/activities/*/safety/feedback', async (route) => {
		feedbackCalls.push(route.request().postDataJSON());
		await route.fulfill({ status: 201, json: { id: crypto.randomUUID() } });
	});

	await page.route('**/api/activities/*/safety/*/acknowledge', async (route) => {
		const parts = new URL(route.request().url()).pathname.split('/');
		const detectionId = parts.at(-2);
		const activityId = parts.at(-4);
		const a = activities.find((x) => x.id === activityId);
		const det = a?.safety.detections.find((d) => d.id === detectionId);
		if (!a || !det) {
			await route.fulfill({ status: 404, json: { detail: 'safety detection not found' } });
			return;
		}
		det.acknowledged = true;
		a.safety = {
			receipt_state: recomputeReceiptState(a.safety.detections),
			scan_incomplete: false,
			counts: {
				total: a.safety.detections.length,
				acknowledged: a.safety.detections.filter((d) => d.acknowledged).length,
				not_in_note: a.safety.detections.filter((d) => !d.in_note).length
			},
			detections: a.safety.detections
		};
		await route.fulfill({ json: { acknowledged: true } });
	});

	// GET (re-fetch) / PUT (autosave). Registered after the more specific `/safety/*` routes
	// above so Playwright's last-registered-wins matching doesn't swallow them.
	await page.route('**/api/activities/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await route.fulfill({ json: a });
		} else if (req.method() === 'PUT') {
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: a });
		} else {
			await route.continue();
		}
	});

	return client;
}

async function generateNote(page: Page, client: FakeClient) {
	await page.goto('/');
	await page.getByTestId('client-list-item').filter({ hasText: client.identifier }).click();

	const captureText = page.getByTestId('capture-text');
	await expect(captureText).toBeVisible();
	await captureText.fill('Client reported increased distress and some concerning statements this week.');
	await page.getByTestId('generate-button').click();

	await expect(page.getByTestId('note-view')).toBeVisible();
	await expect(page.getByTestId('note-generating')).not.toBeAttached();
}

test('over-call flags a detection without gating acknowledge; under-call reports a missed statement', async ({
	page
}) => {
	const feedbackCalls: any[] = [];
	const client = await mockClientAndActivity(page, feedbackCalls);
	await generateNote(page, client);

	const banner = page.getByTestId('safety-banner');
	await expect(banner).toBeVisible();

	// over-call: flag "not a real concern"; the acknowledge button MUST remain (gate intact)
	await page.getByTestId('safety-overcall-button').first().click();
	await expect.poll(() => feedbackCalls.filter((c) => c.kind === 'over_call').length).toBe(1);
	await expect(page.getByTestId('safety-acknowledge-button').first()).toBeVisible();

	// the over-call button flips to a quiet "reported" badge, and the acknowledge flow is
	// still fully independent — acknowledging afterwards still works normally.
	await expect(page.getByTestId('safety-overcalled-badge').first()).toBeVisible();
	await page.getByTestId('safety-acknowledge-button').first().click();
	await expect(page.getByTestId('safety-acknowledged-badge').first()).toBeVisible();

	// under-call: report a missed statement
	await page.getByTestId('safety-undercall-open').click();
	await page.getByTestId('safety-undercall-input').fill('everyone is better off without me');
	await page.getByTestId('safety-undercall-submit').click();
	await expect.poll(() => feedbackCalls.filter((c) => c.kind === 'under_call').length).toBe(1);
});

// The highest-value under-call case: the scan found nothing at all, so `SafetyBanner` never
// renders — the under-call control must still be reachable right where the banner would be.
test('under-call control is available even when the safety banner is hidden (scan found nothing)', async ({
	page
}) => {
	const client = makeClient();
	const activities: FakeActivity[] = [];
	const feedbackCalls: any[] = [];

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
				safety: {
					receipt_state: 'none',
					scan_incomplete: false,
					counts: { total: 0, acknowledged: 0, not_in_note: 0 },
					detections: []
				},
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

	await page.route('**/api/activities/*/safety/feedback', async (route) => {
		feedbackCalls.push(route.request().postDataJSON());
		await route.fulfill({ status: 201, json: { id: crypto.randomUUID() } });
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
			await route.fulfill({ json: a });
		} else if (req.method() === 'PUT') {
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: a });
		} else {
			await route.continue();
		}
	});

	await generateNote(page, client);

	await expect(page.getByTestId('safety-banner')).not.toBeAttached();
	await expect(page.getByTestId('safety-undercall-open')).toBeVisible();

	await page.getByTestId('safety-undercall-open').click();
	await page.getByTestId('safety-undercall-input').fill('a statement the scan should have caught');
	await page.getByTestId('safety-undercall-submit').click();
	await expect.poll(() => feedbackCalls.filter((c) => c.kind === 'under_call').length).toBe(1);
});
