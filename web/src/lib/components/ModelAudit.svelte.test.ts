// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { render, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, beforeEach, vi } from 'vitest';
import ModelAudit from './ModelAudit.svelte';
import * as api from '$lib/api/activities';
import type { ModelAuditView } from '$lib/api/activities';
import { ui } from '$lib/stores/ui.svelte';

vi.mock('$lib/api/activities', async (importOriginal) => {
	const actual = await importOriginal<typeof import('$lib/api/activities')>();
	return { ...actual, getAudit: vi.fn() };
});

const cloudView: ModelAuditView = {
	status: 'available',
	calls: [
		{ label: 'synthesis', egress: true, provider: 'anthropic', tier: 4,
			sent: 'note about [PERSON_1]', response: 'note about Jane',
			raw_response: 'note about [PERSON_1]',
			substitutions: [{ placeholder: '[PERSON_1]', replacement: 'Jane' }], entities_redacted: 1 },
		{ label: 'safety-scan', egress: true, provider: 'anthropic', tier: 4,
			sent: 'scan [PERSON_1]', response: 'none', raw_response: 'none', substitutions: [], entities_redacted: 1 }
	]
};

beforeEach(() => vi.mocked(api.getAudit).mockReset());

test('lazy: no fetch until expanded, then synthesis headline shows', async () => {
	vi.mocked(api.getAudit).mockResolvedValue(cloudView);
	const { getByTestId, findByTestId } = render(ModelAudit, { props: { activityId: 'a1' } });
	expect(api.getAudit).not.toHaveBeenCalled();
	await fireEvent.click(getByTestId('model-audit-toggle'));
	const sent = await findByTestId('model-audit-sent');
	expect(sent.textContent).toContain('[PERSON_1]');       // masked payload shown
	expect(sent.textContent).not.toContain('Jane');
	// The OTHER half of the honesty contract: the rehydrated response DOES carry the real
	// name (restored on-device), while the sent/raw payloads only ever held the placeholder.
	const response = await findByTestId('model-audit-response');
	expect(response.textContent).toContain('Jane');
	expect(response.textContent).not.toContain('[PERSON_1]');
});

test('rehydration (i) reveals substitutions + raw response; never a real name on the wire', async () => {
	vi.mocked(api.getAudit).mockResolvedValue(cloudView);
	const { getByTestId, findByTestId } = render(ModelAudit, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('model-audit-toggle'));
	await findByTestId('model-audit-sent');
	await fireEvent.click(getByTestId('model-audit-rehydration'));
	const raw = await findByTestId('model-audit-raw-response');
	expect(raw.textContent).toContain('[PERSON_1]');        // model's actual output = placeholder
	expect(raw.textContent).not.toContain('Jane');
});

test('toggle has aria-controls pointing at the region id', () => {
	const { getByTestId } = render(ModelAudit, { props: { activityId: 'a1' } });
	const toggle = getByTestId('model-audit-toggle');
	const controls = toggle.getAttribute('aria-controls');
	expect(controls).toBeTruthy();
	expect(document.getElementById(controls!)).not.toBeNull();
});

test('signed/cleared shows the honest line', async () => {
	vi.mocked(api.getAudit).mockResolvedValue({ status: 'cleared', calls: [] });
	const { getByTestId, findByTestId } = render(ModelAudit, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('model-audit-toggle'));
	expect(await findByTestId('model-audit-cleared')).toBeTruthy();
});

// Fix wave, Important 1 (2026-08-02): a draft that has NEVER been signed — because Generate
// never ran, or because a draft-scoped source delete nulled `model_audit` along with the
// capture it was built from — used to fall into the same `'cleared'` branch as a genuinely
// signed note and say "...were cleared when this note was signed", naming an event (a sign)
// that never happened. `get_audit` now distinguishes this as `'unavailable'`; the copy here
// names no event, just the current fact.
test('an unsigned draft with no stored audit gets a no-event line, not "...signed"', async () => {
	vi.mocked(api.getAudit).mockResolvedValue({ status: 'unavailable', calls: [] });
	const { getByTestId, findByTestId, queryByTestId } = render(ModelAudit, {
		props: { activityId: 'a1' }
	});
	await fireEvent.click(getByTestId('model-audit-toggle'));
	const unavailable = await findByTestId('model-audit-unavailable');
	expect(unavailable.textContent).toBe('The full prompt & response are no longer stored for this note.');
	expect(queryByTestId('model-audit-cleared')).toBeNull();
});

// Fix wave, Critical 2 (2026-08-02). Reproduced: reopen a draft, expand this panel (the
// synthesis payload embeds the capture verbatim after "ORIGINAL SESSION CONTENT:"), then
// delete "My own notes" in SourcePanel below — before this fix the cache fetched on first
// expand and kept forever, so this panel went on rendering her session account word for word
// while SourcePanel repainted to "You deleted this on...". Same invalidation token SourcePanel
// uses (`${activityId}:${ui.sourceRevision}`).
test('a sourceRevision bump drops the cached payload — it does not keep showing the deleted capture', async () => {
	vi.mocked(api.getAudit).mockResolvedValue(cloudView);
	const { getByTestId, findByTestId, queryByTestId } = render(ModelAudit, {
		props: { activityId: 'a1' }
	});
	await fireEvent.click(getByTestId('model-audit-toggle'));
	await findByTestId('model-audit-sent'); // the verbatim capture is on screen, cached

	// The server is now the authority: the source was just deleted, so a re-read returns
	// 'unavailable' — the delete already nulled model_audit server-side.
	vi.mocked(api.getAudit).mockResolvedValue({ status: 'unavailable', calls: [] });
	ui.bumpSourceRevision('a1');

	await waitFor(() => expect(queryByTestId('model-audit-unavailable')).toBeTruthy());
	expect(queryByTestId('model-audit-sent')).toBeNull();
	expect(queryByTestId('model-audit-call')).toBeNull();
});

// The other half: closing the panel across a bump must drop the cache too, not just refetch
// while open — otherwise re-expanding without a fresh fetch would resurrect the stale payload.
test('closing across a sourceRevision bump drops the cache — re-expanding re-fetches, not resurrects', async () => {
	vi.mocked(api.getAudit).mockResolvedValue(cloudView);
	const { getByTestId, findByTestId, queryByTestId } = render(ModelAudit, {
		props: { activityId: 'a1' }
	});
	await fireEvent.click(getByTestId('model-audit-toggle'));
	await findByTestId('model-audit-sent');
	await fireEvent.click(getByTestId('model-audit-toggle')); // collapse

	vi.mocked(api.getAudit).mockResolvedValue({ status: 'unavailable', calls: [] });
	ui.bumpSourceRevision('a1');

	await fireEvent.click(getByTestId('model-audit-toggle')); // re-expand
	const unavailable = await findByTestId('model-audit-unavailable');
	expect(unavailable).toBeTruthy();
	expect(queryByTestId('model-audit-sent')).toBeNull();
	expect(api.getAudit).toHaveBeenCalledTimes(2);
});

// Custody, not location. This label said "Sent to the on-device model" until 2026-07-31 —
// false on a LAN/appliance deployment, where the local model runs on the server rather than
// the machine holding the browser. Full-string equality, not toContain: a partial match on
// the first half of a sentence cannot see a defect in the second half.
test('a local call names custody, never a location', async () => {
	vi.mocked(api.getAudit).mockResolvedValue({
		status: 'available',
		calls: [
			{ label: 'synthesis', egress: false, provider: 'local', tier: 1,
				sent: 'note about Jane', response: 'drafted note', raw_response: 'drafted note',
				substitutions: [], entities_redacted: 0 }
		]
	});
	const { getByTestId, findByTestId } = render(ModelAudit, { props: { activityId: 'a1' } });
	await fireEvent.click(getByTestId('model-audit-toggle'));
	const call = await findByTestId('model-audit-call');
	const headline = call.querySelector('p') as HTMLParagraphElement;
	expect(headline.textContent).toBe('Sent to the local model — on equipment you control');
});
