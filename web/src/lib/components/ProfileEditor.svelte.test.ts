// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { render, screen, waitFor, fireEvent } from '@testing-library/svelte';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import ProfileEditor from './ProfileEditor.svelte';
import { ui } from '$lib/stores/ui.svelte';

// ProfileEditor takes NO props — it keys off `ui.selectedClientId` and loads through
// `getClient` (see its FR-CM-4 $effect). Drive it the way the app does.
const BASE_CLIENT = {
	id: 'c1',
	identifier: 'CL-1',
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
	created_at: '2026-07-01T00:00:00Z',
	updated_at: '2026-07-01T00:00:00Z',
	retain_therapist_source: null as boolean | null,
	retain_transcript: null as boolean | null,
	archived_at: null as string | null
};

type FakeClient = typeof BASE_CLIENT;

const EMPTY_SUMMARY = {
	therapist_source: { kept: 0, total: 0 },
	transcript: { kept: 0, total: 0 }
};

let loaded = { ...BASE_CLIENT };
// Overridable per-test so the FR-CM-4 switch test can give a second client (c2) its own data
// and its own delayed resolution, without disturbing every other test's simple default.
let getClientImpl: (id: string) => Promise<FakeClient> = async () => loaded;
const setClientRetention = vi.fn(async (_id: string, patch: Record<string, unknown>) => ({
	...loaded,
	...patch
}));
const getSourceSummary = vi.fn(async (_id: string) => EMPTY_SUMMARY);
const deleteClientSource = vi.fn(async (_id: string, _kind: string) => undefined);
const archiveClient = vi.fn(async (_id: string) => {
	loaded = { ...loaded, archived_at: '2026-07-27T00:00:00Z' };
	return loaded;
});
const unarchiveClient = vi.fn(async (_id: string) => {
	loaded = { ...loaded, archived_at: null };
	return loaded;
});

vi.mock('$lib/api/client', () => ({
	getClient: (id: string) => getClientImpl(id),
	updateClient: vi.fn(async () => loaded),
	setClientRetention: (id: string, patch: Record<string, unknown>) =>
		setClientRetention(id, patch),
	getSourceSummary: (id: string) => getSourceSummary(id),
	deleteClientSource: (id: string, kind: string) => deleteClientSource(id, kind),
	archiveClient: (id: string) => archiveClient(id),
	unarchiveClient: (id: string) => unarchiveClient(id)
}));

let retentionDefaultsImpl: () => Promise<{
	retain_therapist_source: boolean;
	retain_transcript: boolean;
}> = async () => ({ retain_therapist_source: true, retain_transcript: false });

vi.mock('$lib/api/retention', () => ({
	getRetentionDefaults: () => retentionDefaultsImpl()
}));

describe('ProfileEditor — per-client retention override', () => {
	beforeEach(() => {
		vi.clearAllMocks();
		loaded = { ...BASE_CLIENT };
		getClientImpl = async () => loaded;
		retentionDefaultsImpl = async () => ({
			retain_therapist_source: true,
			retain_transcript: false
		});
		ui.selectClient('c1');
	});

	it('offers three states, not a binary toggle', async () => {
		render(ProfileEditor);
		const group = await screen.findByTestId('client-retention-therapist-source');
		expect(group.querySelectorAll('input[type="radio"]').length).toBe(3);
	});

	it('shows inherit as selected when the column is null', async () => {
		render(ProfileEditor);
		const inherit = (await screen.findByTestId(
			'retention-therapist-source-inherit'
		)) as HTMLInputElement;
		expect(inherit.checked).toBe(true);
	});

	it('names the workspace default as "keep" when that is what it resolves to', async () => {
		render(ProfileEditor);
		const inherit = await screen.findByTestId('retention-therapist-source-inherit');
		// Tight enough that it cannot also match "(don't keep)" — a loose /keep/i would pass on
		// the wrong-outcome case too, which is exactly how this went unpinned before.
		await waitFor(() => expect(inherit.parentElement?.textContent).toMatch(/\(keep\)/));
	});

	it("names the workspace default as \"don't keep\" when that is what it resolves to", async () => {
		render(ProfileEditor);
		const inherit = await screen.findByTestId('retention-transcript-inherit');
		await waitFor(() => expect(inherit.parentElement?.textContent).toMatch(/\(don't keep\)/));
	});

	it('names no outcome when the workspace default fails to load', async () => {
		retentionDefaultsImpl = async () => {
			throw new Error('network down');
		};
		render(ProfileEditor);
		const inherit = await screen.findByTestId('retention-therapist-source-inherit');
		// Naming the wrong outcome is worse than naming none — the label must stay bare, never
		// guess "(keep)" or "(don't keep)".
		await waitFor(() => expect(inherit.parentElement?.textContent?.trim()).toBe('Use my default'));
	});

	it('sends an explicit null when returning to inherit', async () => {
		loaded = { ...BASE_CLIENT, retain_therapist_source: false };
		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('retention-therapist-source-inherit'));
		await waitFor(() =>
			expect(setClientRetention).toHaveBeenCalledWith('c1', { retain_therapist_source: null })
		);
	});

	it('reverts the visible selection when the save fails, not just the underlying state', async () => {
		// Regression: a native <input type="radio"> flips its own DOM `checked` on click
		// regardless of Svelte's reactivity. Reassigning state back to the SAME value it already
		// held (a naive revert) is a no-op for Svelte's per-node checked cache, so without an
		// optimistic write the radio would keep showing "Keep" even though the save failed and
		// the stored value is still `null` (inherit).
		setClientRetention.mockRejectedValueOnce(new Error('boom'));
		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('retention-therapist-source-keep'));
		await waitFor(() => expect(setClientRetention).toHaveBeenCalled());
		await waitFor(() => {
			const inherit = screen.getByTestId('retention-therapist-source-inherit') as HTMLInputElement;
			const keep = screen.getByTestId('retention-therapist-source-keep') as HTMLInputElement;
			expect(inherit.checked).toBe(true);
			expect(keep.checked).toBe(false);
		});
		expect(screen.getByTestId('client-retention-error').textContent).toMatch(/unchanged/i);
	});

	it('displays what the server actually stored, not merely what was requested', async () => {
		// Receipt doctrine: report storage, not intent.
		setClientRetention.mockResolvedValueOnce({ ...loaded, retain_therapist_source: true });
		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('retention-therapist-source-discard'));
		await waitFor(() => {
			const keep = screen.getByTestId('retention-therapist-source-keep') as HTMLInputElement;
			expect(keep.checked).toBe(true);
		});
	});

	it('names the amendment-verification cost at the point of decision for my own notes', async () => {
		render(ProfileEditor);
		const group = await screen.findByTestId('client-retention-therapist-source');
		expect(group.textContent).toMatch(/amend/i);
	});

	it('does not tie the transcript control to amendment verification (transcripts are not used for it)', async () => {
		render(ProfileEditor);
		const group = await screen.findByTestId('client-retention-transcript');
		expect(group.textContent).not.toMatch(/amend/i);
	});

	it('keeps the glosses that make the privacy stake concrete', async () => {
		render(ProfileEditor);
		const therapistGroup = await screen.findByTestId('client-retention-therapist-source');
		expect(therapistGroup.textContent).toMatch(/your own account of it/i);
		const transcriptGroup = await screen.findByTestId('client-retention-transcript');
		expect(transcriptGroup.textContent).toMatch(/what your client said/i);
	});

	// Retention slice 1 fix-round, Important 3: the section never said WHEN the override takes
	// effect. A therapist could open a client, see material she doesn't want kept, pick "Delete
	// when I sign", and believe she'd just acted on that client's EXISTING notes — she hasn't;
	// nothing is destroyed retroactively (spec §6) and there is no delete affordance yet
	// (slice 2). Mirrors the equivalent pin on `/settings`'s page subtitle.
	it('states the override takes effect on future signs only, and never implies a delete affordance for existing notes', async () => {
		render(ProfileEditor);
		const description = await screen.findByTestId('client-retention-description');
		expect(description.textContent).toMatch(/notes you sign\s+from now on/i);
		expect(description.textContent).not.toMatch(/delete existing/i);
		expect(description.textContent).not.toMatch(/remove (it|existing)/i);
	});

	// Fix-wave round 2, Important 1: an earlier draft of the sentence above claimed "it doesn't
	// change or delete anything already signed" — false for the therapist-source control, whose
	// purge (`purge_therapist_source`) is CHAIN-scoped (`activities.py:445`): setting it to
	// "Delete when I sign" and then signing an AMENDMENT destroys the already-signed PARENT
	// version's capture/draft/detections/feedback/quotes. The description must never claim
	// existing signed material is safe from a later sign on the same chain.
	it('never claims that signing under this override leaves already-signed material untouched (it does not — the therapist-source purge is chain-scoped)', async () => {
		render(ProfileEditor);
		const description = await screen.findByTestId('client-retention-description');
		expect(description.textContent).not.toMatch(/already signed/i);
	});

	it('associates the hint text with each radio group for screen readers', async () => {
		render(ProfileEditor);
		const group = await screen.findByTestId('client-retention-therapist-source');
		const describedBy = group.getAttribute('aria-describedby');
		expect(describedBy).toBeTruthy();
		const first = describedBy!.split(' ')[0];
		expect(document.getElementById(first)?.textContent).toMatch(/your own account of it/i);
	});

	it('clears the override state when the selected client changes (FR-CM-4)', async () => {
		render(ProfileEditor);
		await screen.findByTestId('client-retention-therapist-source');
		ui.selectClient(null);
		await waitFor(() =>
			expect(screen.queryByTestId('client-retention-therapist-source')).toBeNull()
		);
	});

	it('does not show the previous client while the next one is still loading (FR-CM-4, switch not just deselect)', async () => {
		const c2: FakeClient = { ...BASE_CLIENT, id: 'c2', retain_therapist_source: true };
		let resolveC2: (() => void) | undefined;
		getClientImpl = (id: string) => {
			if (id === 'c2') {
				return new Promise<FakeClient>((resolve) => {
					resolveC2 = () => resolve(c2);
				});
			}
			return Promise.resolve(loaded);
		};

		render(ProfileEditor);
		await screen.findByTestId('client-retention-therapist-source');

		ui.selectClient('c2');
		// FR-CM-4: the section must disappear immediately rather than keep showing c1's values
		// while c2's fetch is still in flight.
		await waitFor(() =>
			expect(screen.queryByTestId('client-retention-therapist-source')).toBeNull()
		);

		resolveC2?.();
		await waitFor(() => {
			const keep = screen.getByTestId('retention-therapist-source-keep') as HTMLInputElement;
			expect(keep.checked).toBe(true); // c2's own value, not c1's
		});
	});
});

describe('ProfileEditor — per-client source roll-up, bulk delete, archive', () => {
	beforeEach(() => {
		vi.clearAllMocks();
		loaded = { ...BASE_CLIENT };
		getClientImpl = async () => loaded;
		retentionDefaultsImpl = async () => ({
			retain_therapist_source: true,
			retain_transcript: false
		});
		getSourceSummary.mockResolvedValue(EMPTY_SUMMARY);
		ui.selectClient('c1');
	});

	it('states how many notes still hold each source, from the server summary', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		const rollup = await screen.findByTestId('client-source-rollup');
		expect(rollup.textContent).toMatch(/6 of 9/);
		expect(rollup.textContent).toMatch(/1 of 9/);
		// Round-3 review, Minor 5: the roll-up covers signed notes only, so it must not read as a
		// completeness claim — a draft holding her capture is invisible here by design.
		expect(rollup.textContent).toMatch(/signed notes/i);
		expect(screen.getByTestId('client-source-rollup-scope').textContent).toMatch(
			/draft you.{0,3}re still working on isn.{0,3}t counted here/i
		);
	});

	it('disables "Delete all" for a source that has nothing left to delete', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 0, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		const therapistBtn = screen.getByTestId('bulk-delete-therapist-source') as HTMLButtonElement;
		const transcriptBtn = screen.getByTestId('bulk-delete-transcript') as HTMLButtonElement;
		expect(therapistBtn.disabled).toBe(true);
		expect(transcriptBtn.disabled).toBe(false);
	});

	it('stays disabled until the client ID is typed exactly (trimmed)', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));

		const yes = screen.getByTestId('bulk-delete-yes') as HTMLButtonElement;
		expect(yes.disabled).toBe(true);

		// Near-miss: not the client's identifier.
		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL' } });
		expect(yes.disabled).toBe(true);

		// Surrounding whitespace around an otherwise-exact value is trimmed before comparing.
		await fireEvent.input(screen.getByTestId('bulk-delete-name'), {
			target: { value: '  CL-1  ' }
		});
		expect(yes.disabled).toBe(false);

		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL-1X' } });
		expect(yes.disabled).toBe(true);

		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL-1' } });
		expect(yes.disabled).toBe(false);
	});

	it('names the note count from the server summary in the bulk confirmation, not a UI-assembled number', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		const confirm = screen.getByTestId('bulk-delete-confirm');
		expect(confirm.textContent).toMatch(/6 notes/);
	});

	it('deletes nothing until the confirmation is accepted', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		expect(deleteClientSource).not.toHaveBeenCalled();
	});

	it('deletes and re-reads the server summary once the typed value matches exactly', async () => {
		getSourceSummary.mockResolvedValueOnce({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL-1' } });

		// The refreshed summary the panel must re-read, not decrement locally, after the delete.
		getSourceSummary.mockResolvedValueOnce({
			therapist_source: { kept: 0, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		await fireEvent.click(screen.getByTestId('bulk-delete-yes'));

		await waitFor(() => expect(deleteClientSource).toHaveBeenCalledWith('c1', 'therapist_source'));
		await waitFor(() =>
			expect(screen.getByTestId('client-source-rollup').textContent).toMatch(/0 of 9/)
		);
	});

	it('a successful bulk delete bumps sourceRevision', async () => {
		const before = ui.sourceRevision;
		getSourceSummary.mockResolvedValueOnce({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL-1' } });

		getSourceSummary.mockResolvedValueOnce({
			therapist_source: { kept: 0, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		await fireEvent.click(screen.getByTestId('bulk-delete-yes'));

		await waitFor(() => expect(deleteClientSource).toHaveBeenCalledWith('c1', 'therapist_source'));
		await waitFor(() => expect(ui.sourceRevision).toBe(before + 1));
	});

	it('the roll-up re-reads when source material changes in another pane', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 0, total: 2 },
			transcript: { kept: 1, total: 2 }
		});
		ui.selectClient('c1');
		render(ProfileEditor);
		await screen.findByText(/kept on 1 of 2 notes/i);

		// She deletes that transcript from the note's own panel in the centre pane.
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 0, total: 2 },
			transcript: { kept: 0, total: 2 }
		});
		ui.bumpSourceRevision();

		await waitFor(() => expect(getSourceSummary).toHaveBeenCalledTimes(2));
		expect(screen.queryByText(/kept on 1 of 2 notes/i)).toBeNull();
	});

	it('a bump re-reads the roll-up without resetting an open bulk-delete dialog', async () => {
		// The re-read must not live in the client-switch effect: that effect clears bulkKind,
		// bulkName, archiveConfirming and the in-flight flags, so a bump would tear down a dialog
		// she is in the middle of using.
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 2, total: 2 },
			transcript: { kept: 0, total: 2 }
		});
		ui.selectClient('c1');
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');

		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		const name = screen.getByTestId('bulk-delete-name') as HTMLInputElement;
		await fireEvent.input(name, { target: { value: 'CL-1' } });

		ui.bumpSourceRevision();
		await waitFor(() => expect(getSourceSummary).toHaveBeenCalledTimes(2));

		// The dialog and the typed confirmation both survive the re-read.
		expect(screen.getByTestId('bulk-delete-confirm')).toBeTruthy();
		expect((screen.getByTestId('bulk-delete-name') as HTMLInputElement).value).toBe('CL-1');
	});

	it('shows an error and keeps the confirmation open when the delete fails, without deleting anything', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		deleteClientSource.mockRejectedValueOnce(new Error('boom'));
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL-1' } });
		await fireEvent.click(screen.getByTestId('bulk-delete-yes'));
		await waitFor(() => expect(deleteClientSource).toHaveBeenCalled());
		expect(screen.getByTestId('bulk-delete-confirm')).toBeTruthy();
	});

	it('says the archive dialog does not delete anything, in custody framing, never location framing', async () => {
		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('archive-client'));
		const dialog = await screen.findByTestId('archive-confirm');
		expect(dialog.textContent).toMatch(/stay retrievable/i);
		expect(dialog.textContent).toMatch(/nothing is deleted/i);
		expect(dialog.textContent).toMatch(/stays kept/i);
		expect(dialog.textContent).not.toMatch(/on your (device|computer)/i);
	});

	it('does not archive until the archive dialog is confirmed', async () => {
		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('archive-client'));
		await screen.findByTestId('archive-confirm');
		expect(archiveClient).not.toHaveBeenCalled();
	});

	it('archives on confirm and flips the action to bring the client back', async () => {
		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('archive-client'));
		await fireEvent.click(await screen.findByTestId('archive-confirm-yes'));
		await waitFor(() => expect(archiveClient).toHaveBeenCalledWith('c1'));
		await waitFor(() =>
			expect(screen.getByTestId('archive-client').textContent).toMatch(/bring this client back/i)
		);
	});

	it('unarchives directly (no confirmation) when already archived', async () => {
		loaded = { ...BASE_CLIENT, archived_at: '2026-07-20T00:00:00Z' };
		render(ProfileEditor);
		const btn = await screen.findByTestId('archive-client');
		expect(btn.textContent).toMatch(/bring this client back/i);
		await fireEvent.click(btn);
		await waitFor(() => expect(unarchiveClient).toHaveBeenCalledWith('c1'));
		expect(screen.queryByTestId('archive-confirm')).toBeNull();
	});

	// Regression: the FR-CM-4 client-switch $effect resets every other piece of this section's
	// per-client state (sourceSummary, bulkKind, bulkName, bulkDeleteError, archivedAt,
	// archiveConfirming, archiveError) but omitted the two *busy* flags, `bulkDeleting` and
	// `archiving`. Those are only cleared in their owning async function's `finally`, gated on
	// `if (activeClientId === id)` — a guard that correctly protects against a stale response
	// mutating the wrong client, but as a side effect never fires once she's switched away. Left
	// `true` forever, every destructive control (bulk delete, archive) reads as permanently
	// disabled for the new client and everyone after it, with no error shown.
	it('re-enables the destructive controls for a new client after switching away mid-bulk-delete (in-flight race)', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		let resolveDelete: (() => void) | undefined;
		deleteClientSource.mockImplementationOnce(
			() =>
				new Promise<undefined>((resolve) => {
					resolveDelete = () => resolve(undefined);
				})
		);

		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		await fireEvent.input(screen.getByTestId('bulk-delete-name'), { target: { value: 'CL-1' } });
		await fireEvent.click(screen.getByTestId('bulk-delete-yes'));
		// The delete for c1 is now in flight and will never resolve in this test.

		const c2: FakeClient = { ...BASE_CLIENT, id: 'c2', identifier: 'CL-2' };
		getClientImpl = async (id: string) => (id === 'c2' ? c2 : loaded);
		ui.selectClient('c2');

		await waitFor(() => {
			const rollup = screen.getByTestId('client-source-rollup');
			expect(rollup.textContent).toMatch(/6 of 9/);
		});
		const deleteAllBtn = screen.getByTestId('bulk-delete-therapist-source') as HTMLButtonElement;
		expect(deleteAllBtn.disabled).toBe(false);

		resolveDelete?.();
	});

	it('re-enables the archive control for a new client after switching away mid-archive (in-flight race)', async () => {
		let resolveArchive: ((c: FakeClient) => void) | undefined;
		archiveClient.mockImplementationOnce(
			(_id: string) =>
				new Promise<FakeClient>((resolve) => {
					resolveArchive = resolve;
				})
		);

		render(ProfileEditor);
		await fireEvent.click(await screen.findByTestId('archive-client'));
		await fireEvent.click(await screen.findByTestId('archive-confirm-yes'));
		// The archive for c1 is now in flight and will never resolve in this test.

		const c2: FakeClient = { ...BASE_CLIENT, id: 'c2', identifier: 'CL-2' };
		getClientImpl = async (id: string) => (id === 'c2' ? c2 : loaded);
		ui.selectClient('c2');

		// Re-queried fresh on every poll (not a captured reference): the section unmounts and
		// remounts across the switch (fields briefly goes null), so a stale node reference would
		// never observe the later re-render.
		await waitFor(() => {
			const btn = screen.getByTestId('archive-client') as HTMLButtonElement;
			expect(btn.disabled).toBe(false);
		});

		resolveArchive?.({ ...loaded, archived_at: '2026-07-27T00:00:00Z' });
	});

	it('states the amend-verification cost on the therapist-source bulk delete, mirroring the per-note wording', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-therapist-source'));
		const confirm = screen.getByTestId('bulk-delete-confirm');
		expect(confirm.textContent).toMatch(/amend/i);
	});

	it('does not state the amend-verification cost on the transcript bulk delete (transcripts are never used for it)', async () => {
		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 1, total: 9 }
		});
		render(ProfileEditor);
		await screen.findByTestId('client-source-rollup');
		await fireEvent.click(screen.getByTestId('bulk-delete-transcript'));
		const confirm = screen.getByTestId('bulk-delete-confirm');
		expect(confirm.textContent).not.toMatch(/amend/i);
	});

	// Fix wave, Important 3. Two bulk deletes confirmed at human click speed each start their own
	// roll-up read against the SAME client, so `activeClientId !== id` cannot tell them apart. If
	// the older read lands last, the roll-up repaints PRE-delete counts and re-enables "Delete all"
	// for material that no longer exists — the same false claim this branch exists to remove.
	it('a superseded roll-up read never restores pre-delete counts or re-offers a delete', async () => {
		let resolveStale: (s: unknown) => void = () => {};
		getSourceSummary.mockImplementationOnce(
			() => new Promise((resolve) => { resolveStale = resolve as (s: unknown) => void; }) as never
		);
		render(ProfileEditor); // read #1 — held open

		getSourceSummary.mockResolvedValue({
			therapist_source: { kept: 0, total: 9 },
			transcript: { kept: 0, total: 9 }
		});
		ui.bumpSourceRevision(); // read #2 — the fresher one, resolves first
		await waitFor(() => expect(getSourceSummary).toHaveBeenCalledTimes(2));
		await waitFor(() =>
			expect(screen.getByTestId('client-source-rollup').textContent).toMatch(/kept on 0 of 9/)
		);

		resolveStale({
			therapist_source: { kept: 6, total: 9 },
			transcript: { kept: 4, total: 9 }
		});
		await new Promise((r) => setTimeout(r, 0)); // let the stale response settle

		const rollup = screen.getByTestId('client-source-rollup');
		expect(rollup.textContent).not.toMatch(/kept on 6 of 9/);
		expect(rollup.textContent).not.toMatch(/kept on 4 of 9/);
		expect((screen.getByTestId('bulk-delete-transcript') as HTMLButtonElement).disabled).toBe(true);
	});
});
