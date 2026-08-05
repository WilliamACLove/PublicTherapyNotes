// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { test, expect, type Page } from '@playwright/test';
import type { SafetyDetectionView, SafetyView } from '../src/lib/api/activities';

// The safety banner (P0-2, FR-SAFE) + the Sign gate it drives, mirroring the harness in
// `facts-pill.spec.ts`: mock `/api/clients` + `/api/activities*` with `page.route`, drive the
// real capture -> generate UI, but fake the network boundary so the suite is deterministic
// and needs no backend/gateway/Ollama. Unlike `facts-pill.spec.ts`'s static canned fixture,
// this mock's `safety` object is STATEFUL — the acknowledge endpoints mutate it and the
// receipt_state is recomputed exactly like `app/safety_view.py::safety_receipt_state`
// (needs-review while any detection is unacknowledged, reviewed once all are) — because the
// behavior under test IS that state transition driving the Sign button from disabled to
// enabled.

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
		identifier: 'E2E-SAFETY',
		name: 'Jordan Alvarez',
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
const SPAN_NOT_IN_NOTE = 'He said he has pills saved up for it';

// Mirrors `app/safety_view.py::safety_receipt_state`'s priority order exactly: any
// unacknowledged row wins first, then an incomplete scan, then "reviewed" if rows exist
// at all, else "none". `scanIncomplete/reviewAcknowledged` default to the ordinary
// model-available case so the existing needs-review/reviewed callers below don't need to
// change.
function recomputeReceiptState(
	detections: SafetyDetectionView[],
	scanIncomplete = false
): SafetyView['receipt_state'] {
	if (detections.some((d) => !d.acknowledged)) return 'needs-review';
	if (scanIncomplete) return 'incomplete';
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
		},
		{
			id: crypto.randomUUID(),
			category: 'plan_means_intent',
			span_text: SPAN_NOT_IN_NOTE,
			in_note: false,
			acknowledged: false
		}
	];
	return {
		receipt_state: recomputeReceiptState(detections),
		scan_incomplete: false,
		counts: {
			total: detections.length,
			acknowledged: detections.filter((d) => d.acknowledged).length,
			not_in_note: detections.filter((d) => !d.in_note).length
		},
		detections
	};
}

/**
 * Wires up the same minimal client/activity mock as `facts-pill.spec.ts`, except the created
 * activity's `safety` is a mutable fixture: the acknowledge routes flip a detection's
 * `acknowledged` flag and recompute `receipt_state`/`counts` in place, same rule as the
 * server (`app/safety_view.py::assemble_safety`).
 */
async function mockClientAndActivity(page: Page) {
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

	// Acknowledge one detection: flip its `acknowledged` flag and recompute state, exactly
	// mirroring `app/activities.py::acknowledge_safety` + `safety_view.py`.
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

	// GET (re-fetch, incl. `NoteView`'s post-generation `refreshSafety`) / PUT (autosave) on
	// the single-resource endpoint. Registered after the more specific `/safety/*` routes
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

test('needs-review: banner lists verbatim spans, flags the one missing from the note, and blocks Sign until acknowledged', async ({
	page
}) => {
	const client = await mockClientAndActivity(page);
	await generateNote(page, client);

	const banner = page.getByTestId('safety-banner');
	await expect(banner).toBeVisible();
	await expect(banner).toHaveAttribute('data-state', 'needs-review');

	const rows = page.getByTestId('safety-detection-row');
	await expect(rows).toHaveCount(2);

	const inNoteRow = rows.filter({ hasText: SPAN_IN_NOTE });
	await expect(inNoteRow).toHaveCount(1);
	await expect(inNoteRow.getByTestId('safety-span-text')).toContainText(SPAN_IN_NOTE);
	await expect(inNoteRow.getByTestId('safety-status-chip')).toHaveAttribute('data-in-note', 'true');
	await expect(inNoteRow.getByTestId('safety-status-chip')).toContainText('in your note');

	const notInNoteRow = rows.filter({ hasText: SPAN_NOT_IN_NOTE });
	await expect(notInNoteRow).toHaveCount(1);
	await expect(notInNoteRow.getByTestId('safety-span-text')).toContainText(SPAN_NOT_IN_NOTE);
	await expect(notInNoteRow.getByTestId('safety-status-chip')).toHaveAttribute('data-in-note', 'false');
	await expect(notInNoteRow.getByTestId('safety-status-chip')).toContainText('not in your note — include?');

	// Sign is blocked while either detection is unacknowledged, with an explanation visible
	// so it never reads as an unexplained dead button.
	const signButton = page.getByTestId('sign-button');
	await expect(signButton).toBeDisabled();
	await expect(page.getByTestId('sign-safety-blocked-notice')).toBeVisible();

	// Acknowledge the first row only — Sign must stay disabled with one detection outstanding.
	await inNoteRow.getByTestId('safety-acknowledge-button').click();
	await expect(inNoteRow.getByTestId('safety-acknowledged-badge')).toBeVisible();
	await expect(signButton).toBeDisabled();
	await expect(banner).toHaveAttribute('data-state', 'needs-review');

	// Acknowledge the second row — the mock recomputes receipt_state to 'reviewed', same rule
	// as `safety_view.py`, and Sign should become enabled.
	await notInNoteRow.getByTestId('safety-acknowledge-button').click();
	await expect(notInNoteRow.getByTestId('safety-acknowledged-badge')).toBeVisible();
	await expect(banner).toHaveAttribute('data-state', 'reviewed');
	await expect(page.getByTestId('sign-safety-blocked-notice')).not.toBeAttached();
	await expect(signButton).toBeEnabled();
});

// Fail-safe Sign gate (P0 robustness): `safety` starts `null` and is only populated by
// `NoteView`'s post-generation `refreshSafety` fetch, so the window between "generation
// finished" and "the safety GET landed" — and the permanent state after that GET errors —
// must never read as "nothing to review." Both cases below drive that same window/failure
// directly, rather than relying on the happy mock above ever resolving instantly.
test('sign stays disabled while the safety fetch is in flight, and enables once it resolves clean', async ({
	page
}) => {
	const client = makeClient();
	const activities: FakeActivity[] = [];
	let releaseGet: (() => void) | undefined;
	const getGate = new Promise<void>((resolve) => {
		releaseGet = resolve;
	});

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
				safety: { receipt_state: 'none', scan_incomplete: false, counts: { total: 0, acknowledged: 0, not_in_note: 0 }, detections: [] },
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

	// The single-resource GET (`NoteView`'s `refreshSafety`) deliberately hangs until the test
	// releases `getGate` below — long enough to assert on the "still checking" window without
	// racing a real, near-instant mock response.
	await page.route('**/api/activities/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await getGate;
			await route.fulfill({ json: a });
		} else if (req.method() === 'PUT') {
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: a });
		} else {
			await route.continue();
		}
	});

	await generateNote(page, client);

	// Generation is done and the note is a clean, safety-free draft — but the safety GET
	// hasn't resolved yet, so Sign must stay disabled with the honest "still checking" copy,
	// never silently enabled just because `safety` is still sitting at its initial `null`.
	const signButton = page.getByTestId('sign-button');
	await expect(signButton).toBeDisabled();
	const notice = page.getByTestId('sign-safety-blocked-notice');
	await expect(notice).toBeVisible();
	await expect(notice).toContainText('Checking the session for safety content');

	releaseGet?.();

	// Once the fetch actually lands — even with a genuinely safety-free `'none'` result —
	// Sign enables. The fail-safe gate is about *unknown* state, not a permanent block.
	await expect(signButton).toBeEnabled();
	await expect(notice).not.toBeAttached();
});

test("sign stays disabled with an honest error message if the safety fetch itself fails, and never silently unblocks", async ({
	page
}) => {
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
				safety: { receipt_state: 'none', scan_incomplete: false, counts: { total: 0, acknowledged: 0, not_in_note: 0 }, detections: [] },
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

	// The single-resource GET always 500s — simulating the safety fetch itself failing (e.g.
	// a dropped connection, a server error) rather than ever returning a `safety` payload.
	await page.route('**/api/activities/*', async (route) => {
		const req = route.request();
		const id = new URL(req.url()).pathname.split('/').pop();
		const a = activities.find((x) => x.id === id);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		if (req.method() === 'GET') {
			await route.fulfill({ status: 500, json: { detail: 'boom' } });
		} else if (req.method() === 'PUT') {
			Object.assign(a, req.postDataJSON(), { updated_at: new Date().toISOString() });
			await route.fulfill({ json: a });
		} else {
			await route.continue();
		}
	});

	await generateNote(page, client);

	// The fetch failed outright (not just slow) — Sign must stay disabled, with copy that's
	// honest about the check itself having failed rather than reusing the "still checking" line.
	const signButton = page.getByTestId('sign-button');
	await expect(signButton).toBeDisabled();
	const notice = page.getByTestId('sign-safety-blocked-notice');
	await expect(notice).toBeVisible();
	await expect(notice).toContainText("Couldn't check this session for safety content");

	// No retry loop exists client-side — the disabled state (and its copy) must persist
	// rather than ever flipping to enabled on its own.
	await page.waitForTimeout(500);
	await expect(signButton).toBeDisabled();
});

// The exact dead-end a whole-branch review flagged (mirrors
// `test_incomplete_scan_with_lexicon_detections_is_not_a_dead_end` in
// `services/api/tests/test_safety_gate.py`): the safety model pass failed
// (`scan_status === 'model_unavailable'`), but the deterministic lexicon floor still
// caught a detection. `receipt_state` resolves off that row (`needs-review`, then
// `reviewed` once it's acknowledged) — never bare `'incomplete'` — so the review-
// acknowledge affordance and the Sign gate must key on `safety.scan_incomplete`
// independently of `receipt_state`, or the note becomes permanently unsignable.
test('incomplete scan with a lexicon detection is not a dead end: ack the row, then the scan, then Sign enables', async ({
	page
}) => {
	const client = makeClient();
	const activities: FakeActivity[] = [];
	let reviewAcknowledged = false;

	function currentSafety(detections: SafetyDetectionView[]): SafetyView {
		return {
			receipt_state: recomputeReceiptState(detections, !reviewAcknowledged),
			scan_incomplete: !reviewAcknowledged,
			counts: {
				total: detections.length,
				acknowledged: detections.filter((d) => d.acknowledged).length,
				not_in_note: detections.filter((d) => !d.in_note).length
			},
			detections
		};
	}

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
			const detections: SafetyDetectionView[] = [
				{
					id: crypto.randomUUID(),
					category: 'suicidal_ideation',
					span_text: 'Client said she wants to die',
					in_note: true,
					acknowledged: false
				}
			];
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
				safety: currentSafety(detections),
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
		a.safety = currentSafety(a.safety.detections);
		await route.fulfill({ json: { acknowledged: true } });
	});

	await page.route('**/api/activities/*/safety/acknowledge-review', async (route) => {
		const parts = new URL(route.request().url()).pathname.split('/');
		const activityId = parts.at(-3);
		const a = activities.find((x) => x.id === activityId);
		if (!a) {
			await route.fulfill({ status: 404, json: { detail: 'activity not found' } });
			return;
		}
		reviewAcknowledged = true;
		a.safety = currentSafety(a.safety.detections);
		await route.fulfill({ json: { review_acknowledged: true } });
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

	const banner = page.getByTestId('safety-banner');
	const signButton = page.getByTestId('sign-button');

	// The lexicon-caught detection makes `receipt_state` read `needs-review` — not
	// `incomplete` — even though the scan itself never finished.
	await expect(banner).toBeVisible();
	await expect(banner).toHaveAttribute('data-state', 'needs-review');
	await expect(signButton).toBeDisabled();

	// Acknowledging the only row would, under the old (buggy) gate, have made
	// `receipt_state` read `reviewed` and Sign enable — the dead-end. Instead
	// `scan_incomplete` keeps the banner up (now surfacing the manual-review
	// affordance) and Sign disabled.
	const row = page.getByTestId('safety-detection-row');
	await row.getByTestId('safety-acknowledge-button').click();
	await expect(row.getByTestId('safety-acknowledged-badge')).toBeVisible();
	await expect(banner).toHaveAttribute('data-state', 'incomplete');
	await expect(signButton).toBeDisabled();

	// Clicking the manual-review affordance acknowledges the scan and refetches — once that
	// refetch lands, `scan_incomplete` flips to `false` server-side, so `receipt_state`
	// itself becomes `reviewed` and the whole incomplete-only block (including its own
	// "Manual review recorded" badge) unmounts: the banner's `reviewed` title already
	// communicates that, so there's nothing left needing that block to linger.
	const reviewButton = page.getByTestId('safety-acknowledge-review-button');
	await expect(reviewButton).toBeVisible();
	await reviewButton.click();
	await expect(banner).toHaveAttribute('data-state', 'reviewed');
	await expect(page.getByTestId('safety-acknowledge-review-button')).not.toBeAttached();
	await expect(signButton).toBeEnabled();
});
