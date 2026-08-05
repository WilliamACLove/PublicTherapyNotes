// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect, type Page, type Locator } from '@playwright/test';

// This is a skeleton: it only asserts the app shell built in this task
// (three panes + Simple mode) renders and behaves correctly. The full
// pick-client -> capture -> generate -> edit -> sign happy path is added
// incrementally as each piece lands, and finalized in Task 11.

// SvelteKit server-renders the shell, then hydrates it a moment later — the
// toggle buttons exist in the DOM (and pass Playwright's actionability
// checks) before their click handlers are wired up. `toPass()` re-clicks
// until the expected state shows up instead of racing a single click
// against hydration with an arbitrary sleep.
async function clickUntil(page: Page, testId: string, locator: Locator) {
	await expect(async () => {
		await page.getByTestId(testId).click();
		await expect(locator).toBeVisible({ timeout: 500 });
	}).toPass({ timeout: 5000 });
}

test('renders the three-pane shell', async ({ page }) => {
	await page.goto('/');

	await expect(page.getByTestId('pane-left')).toBeVisible();
	await expect(page.getByTestId('pane-center')).toBeVisible();
	// The right (contextual profile) pane is hidden by default.
	await expect(page.getByTestId('pane-right')).not.toBeAttached();
});

test('the right pane opens via its toggle and can be closed again', async ({ page }) => {
	await page.goto('/');

	await clickUntil(page, 'right-pane-toggle', page.getByTestId('pane-right'));

	await page.getByRole('button', { name: 'Close profile panel' }).click();
	await expect(page.getByTestId('pane-right')).not.toBeAttached();
});

// Task 11: Simple mode moved off the main surface into Settings (nothing
// non-happy-path stays in Shell's header — a plain "Settings" link replaced
// the inline toggle). Toggling it there and navigating back proves the two
// routes share the same `ui` store instance (client-side nav, no reload).
test('Simple mode (in Settings) hides the left and right panes', async ({ page }) => {
	await page.goto('/');

	// Open the right pane first so we can prove Simple mode hides it too.
	await clickUntil(page, 'right-pane-toggle', page.getByTestId('pane-right'));
	await expect(page.getByTestId('pane-left')).toBeVisible();

	await clickUntil(page, 'settings-link', page.getByTestId('simple-mode-toggle'));
	await page.getByTestId('simple-mode-toggle').getByRole('switch').click();
	await page.getByTestId('back-to-workspace').click();

	await expect(page.getByTestId('pane-left')).not.toBeAttached();
	await expect(page.getByTestId('pane-right')).not.toBeAttached();
	await expect(page.getByTestId('pane-center')).toBeVisible();

	// Toggling back off restores the left pane (right stays closed — it
	// remembers it was manually closed, not reopened by Simple mode). The
	// Settings link itself stays reachable regardless of Simple mode, since
	// it lives in the header, above the panes it controls.
	await clickUntil(page, 'settings-link', page.getByTestId('simple-mode-toggle'));
	await page.getByTestId('simple-mode-toggle').getByRole('switch').click();
	await page.getByTestId('back-to-workspace').click();
	await expect(page.getByTestId('pane-left')).toBeVisible();
});

// Task 11: the Settings page itself — default format and default model
// selections persist to `localStorage` and are reflected back after a full
// reload (not just client-side nav), proving the persistence is real and not
// only in-memory component state.
test('Settings: default format and model choices persist across a reload', async ({ page }) => {
	await page.route('**/api/models', async (route) => {
		await route.fulfill({
			json: {
				providers: [
					{
						provider: 'local',
						tier: 1,
						available: true,
						models: [
							{ id: 'gemma4:12b-mlx', size: 0 },
							{ id: 'gemma4:e4b-mlx', size: 0 }
						]
					},
					{
						provider: 'anthropic',
						tier: 4,
						available: true,
						models: [{ id: 'claude-opus-4-8', display_name: 'Claude Opus 4.8' }]
					}
				]
			}
		});
	});

	await page.goto('/settings');

	const soapOption = page.getByTestId('settings-format-option-SOAP');
	await expect(soapOption).toHaveAttribute('aria-pressed', 'false');

	// SvelteKit server-renders this page, then hydrates a moment later — same
	// hydration race `clickUntil` guards against elsewhere in this suite.
	await expect(async () => {
		await soapOption.click();
		await expect(soapOption).toHaveAttribute('aria-pressed', 'true', { timeout: 500 });
	}).toPass({ timeout: 5000 });

	const e4bRadio = page.getByTestId('settings-model-option-gemma4:e4b-mlx').getByRole('radio');
	await expect(async () => {
		await e4bRadio.check();
		await expect(e4bRadio).toBeChecked({ timeout: 500 });
	}).toPass({ timeout: 5000 });

	await page.reload();

	await expect(page.getByTestId('settings-format-option-SOAP')).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(
		page.getByTestId('settings-model-option-gemma4:e4b-mlx').getByRole('radio')
	).toBeChecked();
});

// Task 8: client create/select + clinical profile editor. The compose stack
// (postgres + api) isn't assumed to be running here, so `/api/clients*` is
// mocked in-process with `page.route` — a small stateful fake of the real
// `/v1/clients` endpoints (see `services/api/app/clients.py`), enough to
// exercise the full create -> select -> edit -> autosave -> persist path
// through the real UI code, including a hard reload to prove the edit
// landed server-side rather than just in local component state.
test('create a client, edit their profile, and see it persist across reload', async ({ page }) => {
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

	const clients: FakeClient[] = [];

	function makeClient(patch: Partial<FakeClient>): FakeClient {
		const now = new Date().toISOString();
		return {
			id: crypto.randomUUID(),
			identifier: '',
			name: '',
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
			updated_at: now,
			...patch
		};
	}

	await page.route('**/api/clients', async (route) => {
		const req = route.request();
		if (req.method() === 'GET') {
			await route.fulfill({ json: clients });
		} else if (req.method() === 'POST') {
			const created = makeClient(req.postDataJSON());
			clients.push(created);
			await route.fulfill({ status: 201, json: created });
		} else {
			await route.continue();
		}
	});

	await page.route('**/api/clients/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const idx = clients.findIndex((c) => c.id === id);
		if (idx === -1) {
			await route.fulfill({ status: 404, json: { detail: 'Client not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await route.fulfill({ json: clients[idx] });
		} else if (req.method() === 'PUT') {
			clients[idx] = { ...clients[idx], ...req.postDataJSON(), updated_at: new Date().toISOString() };
			await route.fulfill({ json: clients[idx] });
		} else {
			await route.continue();
		}
	});

	await page.goto('/');

	// Create a client.
	await clickUntil(page, 'new-client-button', page.getByTestId('new-client-identifier'));
	const identifier = `E2E-${Date.now()}`;
	await page.getByTestId('new-client-identifier').fill(identifier);
	await page.getByTestId('new-client-name').fill('Taylor Rivers');
	await page.getByTestId('create-client-submit').click();

	const listItem = page.getByTestId('client-list-item').filter({ hasText: identifier });
	await expect(listItem).toBeVisible();

	// Creating a client selects it; open the profile pane and edit a field.
	await clickUntil(page, 'right-pane-toggle', page.getByTestId('pane-right'));
	const concerns = page.getByLabel('Presenting concerns');
	await concerns.fill('Adjustment to a new job, difficulty sleeping.');
	await concerns.blur();

	await expect(page.getByTestId('autosave-status')).toContainText('Saved');

	// Reload the page (fresh app state) and confirm the edit round-tripped
	// through the (mocked) server rather than only living in memory.
	await page.reload();
	await page.getByTestId('client-list-item').filter({ hasText: identifier }).click();
	await clickUntil(page, 'right-pane-toggle', page.getByTestId('pane-right'));
	await expect(page.getByLabel('Presenting concerns')).toHaveValue(
		'Adjustment to a new job, difficulty sleeping.'
	);
});

// Task 9: free-form capture + streaming note generation. `/api/clients` and
// `/api/activities*` are mocked with `page.route` — the compose stack isn't
// assumed to be running here, and this only needs to exercise the real UI
// code (CaptureForm -> createActivity -> generate -> NoteView), not the
// generation pipeline itself. Streaming is simulated by fulfilling the
// `/generate` route with the complete note wrapped as a single NDJSON `chunk`
// event — Playwright still delivers it through the same `ReadableStream`
// reader `httpNdjsonStream` consumes, it just arrives as one line rather than
// several, which is enough to prove the wiring without standing up
// SSE-style chunking in a mock.
//
// Task 10 continues the same test into edit -> autosave -> Sign -> the trust
// receipt. `activities` below is a small stateful fake of the real
// `/v1/activities` resource (mirrors the `clients` fake above) so the PUT
// (autosave) and POST .../sign the real `NoteView` code issues actually
// mutate server-side state that a subsequent GET reflects — proving the
// autosave round-trips rather than only living in the component's local
// `content`. There's no "reopen a past activity" UI yet (Shell's activity
// history pane is still a placeholder — see Task 10 report), so instead of a
// full `page.reload()` (which would have nothing to re-select), the
// "re-fetch shows the edit" check calls the mocked GET directly from inside
// the page via `page.evaluate` — a real `fetch()` run in the browser context,
// so it goes through the same `page.route` interception as the app's own
// requests, and proves the edit landed in the fake server's record.
test('capture a session and watch the note generate', async ({ page }) => {
	const client = {
		id: crypto.randomUUID(),
		identifier: 'E2E-CAPTURE',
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
		created_at: new Date().toISOString(),
		updated_at: new Date().toISOString()
	};

	const note = [
		'**Problem**',
		'Client reports increased anxiety around work deadlines.',
		'**Intervention**',
		'Used cognitive restructuring to challenge catastrophic thinking.',
		'**Response**',
		'Client engaged well and identified two alternative thoughts.',
		'**Plan**',
		'Continue weekly sessions; practice thought log before next visit.'
	].join('\n');

	await page.route('**/api/clients', async (route) => {
		if (route.request().method() === 'GET') {
			await route.fulfill({ json: [client] });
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
				provenance: { provider: 'local', tier: 1, egress: false, entities_redacted: 0 },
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
		if (a) a.ai_draft = note;
		await route.fulfill({
			contentType: 'application/x-ndjson',
			body: JSON.stringify({ type: 'chunk', text: note }) + '\n'
		});
	});

	// Sign: mirrors `services/api/app/activities.py`'s `sign` — falls back to
	// `ai_draft` if no draft edit was ever saved, then locks the record.
	await page.route('**/api/activities/*/sign', async (route) => {
		const id = new URL(route.request().url()).pathname.split('/').at(-2);
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (a.status !== 'draft') {
			await route.fulfill({ status: 409, json: { detail: 'already signed' } });
			return;
		}
		if (a.final_content === null) a.final_content = a.ai_draft;
		a.status = 'signed';
		a.updated_at = new Date().toISOString();
		await route.fulfill({ json: a });
	});

	// GET (re-fetch) / PUT (autosave) on the single-resource endpoint. The
	// glob's `*` doesn't cross `/`, so this only matches `/api/activities/<id>`
	// — not the two-segment `/generate` or `/sign` routes above.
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

	await page.goto('/');

	await page.getByTestId('client-list-item').filter({ hasText: client.identifier }).click();

	const captureText = page.getByTestId('capture-text');
	await expect(captureText).toBeVisible();
	await captureText.fill(
		'Client came in reporting anxiety about an upcoming work deadline. We practiced reframing.'
	);

	// Defaults: PIRP format, In-Person location — left untouched here since
	// this test is about the generate/stream path, not the picker itself.
	await page.getByTestId('generate-button').click();

	const noteView = page.getByTestId('note-view');
	await expect(noteView).toBeVisible();

	// The generating indicator clears once the (mocked) stream completes.
	await expect(page.getByTestId('note-generating')).not.toBeAttached();

	// Task 10: as soon as generation finishes, the note becomes an editable
	// `<textarea>` (`note-editor`) — its value isn't part of the element's
	// textContent, so the streamed content is checked via `inputValue()`
	// rather than `toContainText` (which is how the pre-Task-10 version of
	// this test read it, back when the note was always read-only text).
	const noteEditor = page.getByTestId('note-editor');
	await expect(noteEditor).toBeVisible();
	const streamedValue = await noteEditor.inputValue();
	expect(streamedValue).toContain('Problem');
	expect(streamedValue).toContain('Intervention');
	expect(streamedValue).toContain('Response');
	expect(streamedValue).toContain('Plan');
	expect(streamedValue).toContain('cognitive restructuring');

	// The AI disclaimer sits below the draft note, reminding the clinician to
	// review before signing — visible for as long as the note is unsigned.
	await expect(page.getByTestId('ai-disclaimer')).toBeVisible();
	await expect(page.getByTestId('ai-disclaimer')).toContainText(
		'AI can make mistakes — review before signing.'
	);

	// Edit a line and let the debounced autosave (`NoteView`'s `saveDraft`) fire.
	expect(activities).toHaveLength(1);
	const activityId = activities[0].id;

	const editedResponseLine =
		'Client engaged well and identified two alternative thoughts, showing strong insight.';
	const editedNote = note.replace(
		'Client engaged well and identified two alternative thoughts.',
		editedResponseLine
	);

	await noteEditor.fill(editedNote);

	await expect(page.getByTestId('note-autosave-status')).toContainText('Saved');

	// "Re-fetch shows the edit": call the mocked GET directly from inside the
	// page (a real `fetch()`, still intercepted by `page.route` above) to
	// prove the PUT actually mutated the fake server's record rather than
	// only the component's local `content`.
	const refetched = await page.evaluate(
		async (id) => (await fetch(`/api/activities/${id}`)).json(),
		activityId
	);
	expect(refetched.final_content).toContain(editedResponseLine);

	// Sign: the note becomes read-only and an Amend action appears.
	await page.getByTestId('sign-button').click();

	await expect(noteView).toHaveAttribute('data-note-status', 'signed');
	await expect(page.getByTestId('note-signed-badge')).toBeVisible();
	await expect(noteEditor).not.toBeAttached();
	await expect(page.getByTestId('amend-button')).toBeVisible();
	await expect(noteView).toContainText(editedResponseLine);

	// Once signed, the disclaimer goes away — there's nothing left to review.
	await expect(page.getByTestId('ai-disclaimer')).not.toBeAttached();

	expect(activities[0].status).toBe('signed');
	expect(activities[0].final_content).toContain(editedResponseLine);

	// The honest trust receipt: the local-only line is affirmative (green,
	// "verified"); facts/safety are visibly pending — never rendered as if
	// verified, per ADR-0005's "grey ≠ green" rule.
	await page.getByTestId('trust-receipt').locator('summary').click();

	const local = page.getByTestId('receipt-egress');
	await expect(local).toBeVisible();
	await expect(local).toHaveAttribute('data-state', 'local');
	await expect(local).toContainText('stayed on equipment you control');
	await expect(local).toHaveClass(/text-sage/);

	const facts = page.getByTestId('receipt-facts');
	await expect(facts).toBeVisible();
	await expect(facts).toHaveAttribute('data-state', 'pending');
	await expect(facts).not.toHaveClass(/sage/);

	const safety = page.getByTestId('receipt-safety');
	await expect(safety).toBeVisible();
	await expect(safety).toHaveAttribute('data-state', 'pending');
	await expect(safety).not.toHaveClass(/sage/);
});
