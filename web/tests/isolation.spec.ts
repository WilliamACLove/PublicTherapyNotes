// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect } from '@playwright/test';

// FR-CM-4 (activity isolation): "switching clients or activities must fully
// clear working state so no content bleeds across contexts." This was
// ClientNote's hardest-won correctness fix (PRD §7.1) — a first-class,
// permanently tested invariant here, not a UI afterthought.
//
// `CaptureForm`'s `$effect` keyed on `ui.selectedClientId` (see that
// component's header comment) is what enforces this: it resets `text`,
// `sessionDate`, `location`, `format`, and — critically — drops `activityId`
// to `null`, which unmounts `NoteView` entirely rather than leaving it
// displaying a previous client's note. This test drives that through the
// real UI: capture + generate for client A, switch to client B, and assert
// the center pane shows no trace of A's session — mirroring the
// `page.route` mocking pattern from `happy-path.spec.ts` (a small stateful
// fake of `/v1/clients` + `/v1/activities`, not a live compose stack).
test('switching clients fully clears the capture form and any in-progress note', async ({
	page
}) => {
	function makeClient(identifier: string, name: string) {
		const now = new Date().toISOString();
		return {
			id: crypto.randomUUID(),
			identifier,
			name,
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

	const clientA = makeClient('E2E-ISO-A', 'Alex Rivera');
	const clientB = makeClient('E2E-ISO-B', 'Bailey Chen');

	await page.route('**/api/clients', async (route) => {
		if (route.request().method() === 'GET') {
			await route.fulfill({ json: [clientA, clientB] });
		} else {
			await route.continue();
		}
	});

	interface FakeActivity {
		id: string;
		client_id: string;
		type: string;
		status: 'draft' | 'signed' | 'amended';
		inputs: Record<string, unknown>;
		ai_draft: string | null;
		final_content: string | null;
		provenance: Record<string, unknown> | null;
		format: string;
		minimum_inference_tier: number;
		created_at: string;
		updated_at: string;
	}

	const activities: FakeActivity[] = [];
	const noteForA = '**Problem**\nClient A reports feeling overwhelmed at work.';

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
		if (a) a.ai_draft = noteForA;
		await route.fulfill({
			contentType: 'application/x-ndjson',
			body: JSON.stringify({ type: 'chunk', text: noteForA }) + '\n'
		});
	});

	await page.goto('/');

	// Capture + generate a note for client A.
	await page.getByTestId('client-list-item').filter({ hasText: clientA.identifier }).click();

	const captureText = page.getByTestId('capture-text');
	await captureText.fill('Client A: overwhelmed at work, practiced grounding exercises.');
	await page.getByTestId('capture-date').fill('2020-01-15');
	await page.getByTestId('capture-location').selectOption('First Telehealth');

	await page.getByTestId('generate-button').click();

	const noteEditor = page.getByTestId('note-editor');
	await expect(noteEditor).toBeVisible();
	await expect(noteEditor).toHaveValue(/Client A reports feeling overwhelmed/);
	expect(activities).toHaveLength(1);

	// Switch to client B — no note has ever been generated for B.
	await page.getByTestId('client-list-item').filter({ hasText: clientB.identifier }).click();

	// The capture text and structured fields reset to a blank slate, not B
	// silently inheriting A's in-progress account.
	await expect(captureText).toHaveValue('');
	await expect(page.getByTestId('capture-date')).toHaveValue(new Date().toISOString().slice(0, 10));
	await expect(page.getByTestId('capture-location')).toHaveValue('In-Person');

	// A's note is gone entirely — `NoteView` is unmounted, not merely cleared
	// or hidden, since `CaptureForm` drops `activityId` back to `null` on the
	// client-switch effect.
	await expect(page.getByTestId('note-view')).not.toBeAttached();
	await expect(noteEditor).not.toBeAttached();
	await expect(page.getByText(/overwhelmed at work/)).not.toBeVisible();

	// Only the one activity (A's) was ever created — switching to B alone
	// didn't create or fetch anything that could bleed content in.
	expect(activities).toHaveLength(1);

	// Switching back to A doesn't resurrect the old capture either — a fresh
	// selection always starts the pane from a clean slate (there's no "reopen
	// a past activity" UI yet; see Task 10's known gaps).
	await page.getByTestId('client-list-item').filter({ hasText: clientA.identifier }).click();
	await expect(captureText).toHaveValue('');
	await expect(page.getByTestId('note-view')).not.toBeAttached();
});
