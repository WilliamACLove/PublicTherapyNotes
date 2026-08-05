// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect } from '@playwright/test';

// Whole-branch-review fix: `services/api/app/activities.py`'s `generate`
// endpoint streams HTTP 200 even when the gateway/local model fails — it
// yields a typed NDJSON error event (`{"type":"error","message":...}`)
// instead of a non-200 status, because the `StreamingResponse` has already
// committed to 200 before the failure is discovered mid-stream. `CaptureForm`'s
// `onGenerate` consumes the typed event stream (`generate()` in
// `$lib/api/activities`) and, on an `error` event, refuses to hand any
// accumulated text to `NoteView` — so a gateway failure never renders as an
// ordinary editable, signable draft under an affirmative `TrustReceipt`. This
// test drives that exact path through the real UI (mocking only
// `/api/activities/*/generate` to return an NDJSON stream ending in an error
// event, simulating the gateway-error branch in `activities.py`) and asserts
// the clinician sees an error message instead, with no note editor, Sign
// button, or trust receipt anywhere in the DOM.
test('an NDJSON error event surfaces as a generation error, never a signable note', async ({
	page
}) => {
	const client = {
		id: crypto.randomUUID(),
		identifier: 'E2E-GENERR',
		name: 'Morgan Lee',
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
		created_at: new Date().toISOString(),
		updated_at: new Date().toISOString()
	};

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
			await route.fulfill({
				status: 201,
				json: {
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
				}
			});
		} else {
			await route.continue();
		}
	});

	// Simulates the gateway-error branch of `activities.py`'s `generate`: HTTP
	// 200, NDJSON body with a partial chunk followed by the terminal error
	// event `gen()` yields when the gateway call fails.
	await page.route('**/api/activities/*/generate', async (route) => {
		await route.fulfill({
			status: 200,
			contentType: 'application/x-ndjson',
			body:
				'{"type":"chunk","text":"partial"}\n' +
				'{"type":"error","message":"generation blocked — the privacy firewall couldn\'t fully de-identify this note, so nothing was sent. Your data stayed on equipment you control."}\n'
		});
	});

	await page.goto('/');

	await page.getByTestId('client-list-item').filter({ hasText: client.identifier }).click();

	const captureText = page.getByTestId('capture-text');
	await expect(captureText).toBeVisible();
	await captureText.fill('Client came in reporting anxiety about an upcoming work deadline.');

	await page.getByTestId('generate-button').click();

	// The surfaced error must be the backend's honest message (from the NDJSON
	// error event), not a hardcoded "local model unreachable" fallback — that
	// would mislabel a privacy-firewall refusal as a connectivity problem.
	await expect(page.getByTestId('generate-error')).toBeVisible();
	await expect(page.getByTestId('generate-error')).toContainText('de-identify');

	// No signable draft, no Sign button, no trust receipt — the marker must
	// never be presented as a clean, reviewable note.
	await expect(page.getByTestId('note-view')).not.toBeAttached();
	await expect(page.getByTestId('note-editor')).not.toBeAttached();
	await expect(page.getByTestId('sign-button')).not.toBeAttached();
	await expect(page.getByTestId('trust-receipt')).not.toBeAttached();

	// The Generate button is usable again (not stuck disabled/spinning).
	await expect(page.getByTestId('generate-button')).toBeEnabled();
	await expect(page.getByTestId('note-generating')).not.toBeAttached();
});
