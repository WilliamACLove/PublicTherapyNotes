// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * The source panel tells her what is retained and why anything is absent. Its whole job is to
 * never blur the reasons together, so these tests assert the six states are distinguishable
 * and that the unstamped one makes no claim at all.
 */
import { render, screen, fireEvent, waitFor } from '@testing-library/svelte';
import { expect, test, vi, beforeEach } from 'vitest';
import SourcePanel from './SourcePanel.svelte';
import type { SourceView } from '$lib/api/activities';
import { ui } from '$lib/stores/ui.svelte';

const getSource = vi.fn();
const deleteSource = vi.fn();
const setActivityRetention = vi.fn();
vi.mock('$lib/api/activities', async (orig) => ({
	...(await orig<typeof import('$lib/api/activities')>()),
	getSource: (...a: unknown[]) => getSource(...a),
	deleteSource: (...a: unknown[]) => deleteSource(...a),
	setActivityRetention: (...a: unknown[]) => setActivityRetention(...a)
}));

function view(over: Partial<SourceView> = {}): SourceView {
	return {
		chain: { position: 1, length: 1 },
		therapist_source: {
			present: true, outcome: 'kept', at: null, scope: 'chain',
			text: 'what I typed', segments: [], held_by_versions: []
		},
		transcript: {
			present: false, outcome: 'never_existed', at: null, scope: 'activity',
			text: null, segments: [], held_by_versions: []
		},
		...over
	} as SourceView;
}

// Braced (not a bare arrow expression): `mockReset()` returns the mock itself, and a `beforeEach`
// that RETURNS a function has that function registered by Vitest as an implicit per-test cleanup
// (see @testing-library/svelte's own `beforeEach(() => { ...; return afterEach })` for the same
// convention used intentionally). Left as a bare expression, `getSource` itself would become that
// cleanup and get invoked with no arguments after every test — including the "failed fetch" test,
// where the mock is still configured to reject, turning a correctly-caught in-component rejection
// into a second, real one that Vitest (correctly) reports as a failure of that test's teardown.
beforeEach(() => {
	getSource.mockReset();
	deleteSource.mockReset();
	setActivityRetention.mockReset();
});

async function open(v: SourceView, status = 'signed') {
	getSource.mockResolvedValue(v);
	render(SourcePanel, { activityId: 'a1', status });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	await waitFor(() => expect(getSource).toHaveBeenCalled());
}

test('the panel is collapsed by default and fetches nothing until opened', () => {
	render(SourcePanel, { activityId: 'a1', status: 'signed' });
	expect(getSource).not.toHaveBeenCalled();
});

test('a kept capture is shown with its text behind a View affordance', async () => {
	await open(view());
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).toMatch(/kept/i);
	expect(screen.queryByTestId('source-therapist_source-body')).toBeNull();
	await fireEvent.click(screen.getByTestId('source-therapist_source-view'));
	expect(screen.getByTestId('source-therapist_source-body').textContent).toContain('what I typed');
});

// Round-3 review, Important 3. This test used to assert "chose not to keep" on a stamp with NO
// override recorded. One shared string served both sources, and the workspace default for a
// transcript is DELETE — so a therapist who never opened Settings was told she chose not to keep
// her client's verbatim transcript. The attribution now requires proof (`override === false`);
// without it the sentence names the event and the date and credits nobody. Corrected here rather
// than preserved.
test('a purged capture names the event and the date without claiming a choice she cannot be shown to have made', async () => {
	await open(view({
		therapist_source: {
			present: false, outcome: 'purged_at_sign', at: '2026-07-20T10:00:00Z',
			scope: 'chain', text: null, segments: [], held_by_versions: [], override: null
		}
	}));
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).toMatch(/not kept/i);
	expect(side.textContent).toMatch(/deleted when you signed/i);
	expect(side.textContent).toMatch(/20 Jul 2026/);
	expect(side.textContent).not.toMatch(/you chose/i);
	expect(screen.queryByTestId('source-therapist_source-view')).toBeNull();
});

test('a purge she DID choose for this session is credited to her', async () => {
	await open(view({
		transcript: {
			present: false, outcome: 'purged_at_sign', at: '2026-07-20T10:00:00Z',
			scope: 'activity', text: null, segments: [], held_by_versions: [], override: false
		}
	}));
	const side = await screen.findByTestId('source-transcript');
	expect(side.textContent).toMatch(/you chose not to keep this/i);
	expect(side.textContent).toMatch(/20 Jul 2026/);
});

test('a transcript deleted by the workspace default is never described as her choice', async () => {
	// The asymmetry that authored the bug: retain_transcript defaults to FALSE (delete), so this
	// is the common path for a therapist who never opened Settings.
	await open(view({
		transcript: {
			present: false, outcome: 'purged_at_sign', at: '2026-07-20T10:00:00Z',
			scope: 'activity', text: null, segments: [], held_by_versions: [], override: null
		}
	}));
	const side = await screen.findByTestId('source-transcript');
	expect(side.textContent).not.toMatch(/you chose/i);
	expect(side.textContent).toMatch(/deleted when you signed/i);
});

test('a source deleted later says so, and does not say it was deleted at signing', async () => {
	await open(view({
		therapist_source: {
			present: false, outcome: 'deleted_on_demand', at: '2026-07-27T10:00:00Z',
			scope: 'chain', text: null, segments: [], held_by_versions: []
		}
	}));
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).toMatch(/you deleted this on 27 Jul 2026/i);
	expect(side.textContent).not.toMatch(/when you signed/i);
});

test('a discarded recording is not described as one that never existed', async () => {
	await open(view({
		transcript: {
			present: false, outcome: 'discarded_at_review', at: '2026-07-26T09:00:00Z',
			scope: 'activity', text: null, segments: [], held_by_versions: []
		}
	}));
	const side = await screen.findByTestId('source-transcript');
	expect(side.textContent).toMatch(/you discarded/i);
	expect(side.textContent).not.toMatch(/no recording was made/i);
});

test('an unstamped note makes no claim about what happened', async () => {
	await open(view({
		therapist_source: {
			present: false, outcome: null, at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: []
		}
	}));
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).toMatch(/no record/i);
	expect(side.textContent).not.toMatch(/chose/i);
	expect(side.textContent).not.toMatch(/you deleted/i);
});

// Round-3 review, Important 1: nothing stamps before sign, and the panel is mounted for drafts
// (that is what enables the override fieldset), so the unstamped branch fired on EVERY draft and
// described a note she is composing right now as one that "was signed before this panel existed".
// The `open()` helper hardcoded status 'signed', which is why the draft x unstamped combination
// was untested.
test('a draft never claims it was signed before this panel existed', async () => {
	await open(view({
		therapist_source: {
			present: false, outcome: null, at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: [], override: null
		}
	}), 'draft');
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).not.toMatch(/signed before this panel existed/i);
	expect(side.textContent).not.toMatch(/was signed/i);
	expect(side.textContent).toMatch(/decided when you sign/i);
});

test('a typed draft says no recording YET, and that the decision comes at sign', async () => {
	// The everyday case: she typed her own account, made no recording. The transcript side is
	// unstamped simply because nothing has been signed.
	await open(view({
		transcript: {
			present: false, outcome: null, at: null, scope: 'activity',
			text: null, segments: [], held_by_versions: [], override: null
		}
	}), 'draft');
	const side = await screen.findByTestId('source-transcript');
	expect(side.textContent).not.toMatch(/signed before this panel existed/i);
	expect(side.textContent).toMatch(/no recording on this note yet/i);
	expect(side.textContent).toMatch(/decided when you sign/i);
});

test('a signed note with no stamp keeps the legacy no-record sentence', async () => {
	// The other half: the draft copy must not swallow the state it was carved out of. A note
	// signed before slice 2 really has no record, and saying so is the honest answer.
	await open(view({
		therapist_source: {
			present: false, outcome: null, at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: [], override: null
		}
	}));
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).toMatch(/signed before this panel existed/i);
	expect(side.textContent).not.toMatch(/decided when you sign/i);
});

// Round-3 review, Important 2: the chain scope sentence was unconditional, so one line after a
// successful delete the panel said "You deleted this on 27 Jul 2026." and then "One copy sits on
// each of the 3 versions of this note" — asserting, present tense, three copies that no longer
// exist.
test('after a delete, the chain scope sentence does not assert copies that are gone', async () => {
	await open(view({
		chain: { position: 3, length: 3 },
		therapist_source: {
			present: false, outcome: 'deleted_on_demand', at: '2026-07-27T10:00:00Z',
			scope: 'chain', text: null, segments: [], held_by_versions: [], override: null
		}
	}));
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).toMatch(/you deleted this on 27 Jul 2026/i);
	expect(side.textContent).not.toMatch(/one copy sits on each/i);
	// Scope is still stated — it is a property of the source, in every state.
	expect(side.textContent).toMatch(/no version of this note holds it/i);
	expect(side.textContent).toMatch(/all 3 versions/i);
});

test('the chain scope sentence claims no copies under never_existed either', async () => {
	await open(view({
		chain: { position: 2, length: 2 },
		therapist_source: {
			present: false, outcome: 'never_existed', at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: [], override: null
		}
	}));
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).not.toMatch(/one copy sits on each/i);
	expect(side.textContent).toMatch(/no version of this note holds it/i);
});

test('the six states share no rendered sentence', async () => {
	const outcomes = [
		['kept', true], ['purged_at_sign', false], ['deleted_on_demand', false],
		['never_existed', false], ['discarded_at_review', false], [null, false]
	] as const;
	const seen: string[] = [];
	for (const [outcome, present] of outcomes) {
		getSource.mockReset();
		const { unmount } = render(SourcePanel, { activityId: 'a1', status: 'signed' });
		getSource.mockResolvedValue(view({
			therapist_source: {
				present, outcome, at: present ? null : '2026-07-20T10:00:00Z',
				scope: 'chain', text: present ? 'x' : null, segments: [], held_by_versions: []
			}
		} as Partial<SourceView>));
		await fireEvent.click(screen.getByTestId('source-panel-toggle'));
		const side = await screen.findByTestId('source-therapist_source');
		seen.push(side.textContent?.replace(/\s+/g, ' ').trim() ?? '');
		unmount();
	}
	expect(new Set(seen).size).toBe(outcomes.length);
});

test('scope sentences are absent on a note that was never amended', async () => {
	await open(view());
	const side = await screen.findByTestId('source-therapist_source');
	expect(side.textContent).not.toMatch(/each of the/i);
	expect(side.textContent).not.toMatch(/version/i);
});

test('on an amended note each source names its own scope, and they differ', async () => {
	await open(view({
		chain: { position: 3, length: 3 },
		transcript: {
			present: false, outcome: 'never_existed', at: null, scope: 'activity',
			text: null, segments: [], held_by_versions: [1]
		}
	}));
	const therapist = (await screen.findByTestId('source-therapist_source')).textContent ?? '';
	const transcript = screen.getByTestId('source-transcript').textContent ?? '';
	expect(therapist).toMatch(/each of the 3 versions/i);
	expect(transcript).toMatch(/version 1/i);
	expect(transcript).toMatch(/nothing you do here/i);
});

test('every rendered string uses custody framing, never location framing', async () => {
	await open(view());
	const panel = await screen.findByTestId('source-panel');
	expect(panel.textContent).toMatch(/equipment you control/i);
	expect(panel.textContent).not.toMatch(/on your (device|computer)/i);
});

test('a failed fetch says so instead of rendering an empty panel', async () => {
	getSource.mockRejectedValue(new Error('nope'));
	render(SourcePanel, { activityId: 'a1', status: 'signed' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	expect(await screen.findByTestId('source-panel-error')).toBeTruthy();
});

test('deleting asks first and names the amendment chain', async () => {
	await open(view({ chain: { position: 3, length: 3 } }));
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	const confirm = await screen.findByTestId('source-confirm');
	expect(confirm.textContent).toMatch(/this note and its 2 amendments/i);
	expect(deleteSource).not.toHaveBeenCalled();
});

test('the therapist-source confirmation names the amend cost', async () => {
	await open(view());
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	const confirm = await screen.findByTestId('source-confirm');
	expect(confirm.textContent).toMatch(/can't be checked against what you originally wrote/i);
});

test('the transcript confirmation does NOT claim an amend cost', async () => {
	await open(view({
		transcript: {
			present: true, outcome: 'kept', at: null, scope: 'activity',
			text: null, segments: [{ text: 'client said something', corrected: false }], held_by_versions: [1]
		}
	}));
	await fireEvent.click(screen.getByTestId('source-transcript-delete'));
	const confirm = await screen.findByTestId('source-confirm');
	expect(confirm.textContent).not.toMatch(/checked against/i);
});

test('the retained transcript marks the lines she corrected', async () => {
	await open(
		view({
			transcript: { present: true, outcome: null, at: null, scope: 'activity', text: null,
				segments: [
					{ text: 'I felt much calmer this week', corrected: true },
					{ text: 'and I slept better', corrected: false }
				],
				held_by_versions: [1], override: null }
		} as Partial<SourceView>)
	);
	await fireEvent.click(screen.getByTestId('source-transcript-view'));
	const body = screen.getByTestId('source-transcript-body');
	expect(body.textContent).toContain('I felt much calmer this week');
	expect(body.textContent).toContain('and I slept better');
	// One marker, on the corrected line only — not on every line, and not absent.
	expect(screen.getAllByTestId('source-segment-corrected')).toHaveLength(1);
});

test('a transcript with no clinician corrections shows no "corrected by you" marker', async () => {
	await open(
		view({
			transcript: { present: true, outcome: null, at: null, scope: 'activity', text: null,
				segments: [
					{ text: 'I felt much calmer this week', corrected: false },
					{ text: 'and I slept better', corrected: false }
				],
				held_by_versions: [1], override: null }
		} as Partial<SourceView>)
	);
	await fireEvent.click(screen.getByTestId('source-transcript-view'));
	const body = screen.getByTestId('source-transcript-body');
	expect(body.textContent).toContain('I felt much calmer this week');
	expect(body.textContent).toContain('and I slept better');
	// This is the case that would catch a future change rendering the marker unconditionally.
	expect(screen.queryAllByTestId('source-segment-corrected')).toHaveLength(0);
});

test('confirming deletes and re-reads the server state rather than assuming success', async () => {
	await open(view());
	deleteSource.mockResolvedValue(undefined);
	getSource.mockResolvedValue(view({
		therapist_source: {
			present: false, outcome: 'deleted_on_demand', at: '2026-07-27T10:00:00Z',
			scope: 'chain', text: null, segments: [], held_by_versions: []
		}
	}));
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	await fireEvent.click(screen.getByTestId('source-confirm-yes'));
	await waitFor(() =>
		expect(screen.getByTestId('source-therapist_source').textContent).toMatch(/you deleted this on/i)
	);
});

test('a successful delete bumps sourceRevision so every surface re-reads', async () => {
	const before = ui.sourceRevision;
	await open(view({ therapist_source: { present: true, outcome: null, at: null, scope: 'chain', text: 'x', segments: [], held_by_versions: [], override: null } } as Partial<SourceView>));
	deleteSource.mockResolvedValue(undefined);
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	await fireEvent.click(screen.getByTestId('source-confirm-yes'));
	await waitFor(() => expect(ui.sourceRevision).toBe(before + 1));
});

test('a failed delete says so and still shows the material as present', async () => {
	await open(view());
	deleteSource.mockRejectedValue(new Error('nope'));
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	await fireEvent.click(screen.getByTestId('source-confirm-yes'));
	expect(await screen.findByTestId('source-delete-error')).toBeTruthy();
	expect(screen.getByTestId('source-therapist_source').textContent).toMatch(/kept/i);
});

test('signing with the panel open re-reads instead of claiming the purged capture is kept', async () => {
	// The exact Part-C repro: client default "Delete when I sign", panel open across the sign.
	const kept = view({
		therapist_source: { present: true, outcome: null, at: null, scope: 'chain',
			text: 'what I typed', segments: [], held_by_versions: [], override: null }
	} as Partial<SourceView>);
	const purged = view({
		therapist_source: { present: false, outcome: 'purged_at_sign', at: '2026-07-30T10:00:00Z',
			scope: 'chain', text: null, segments: [], held_by_versions: [], override: null }
	} as Partial<SourceView>);

	getSource.mockResolvedValue(kept);
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	// Pre-sign, a draft with material present uses the not-yet-decided copy (Task 6), not "Kept".
	await screen.findByText(/Here on equipment you control/);

	getSource.mockResolvedValue(purged);
	ui.bumpSourceRevision();

	await waitFor(() =>
		expect(screen.getByTestId('source-therapist_source').textContent).toMatch(
			/deleted when you signed/
		)
	);
	// The false claim is gone, and so is the control that would 409.
	expect(screen.queryByTestId('source-therapist_source-delete')).toBeNull();
});

test('a draft describes where material is without pre-judging what happens at signing', async () => {
	// Observed in Part-C: a draft whose client default is "Delete when I sign" rendered
	// "Kept on equipment you control" directly above its own override control saying the
	// opposite. Nothing is decided until sign, so the panel must not borrow the outcome word.
	await open(
		view({
			therapist_source: { present: true, outcome: null, at: null, scope: 'chain',
				text: 'x', segments: [], held_by_versions: [], override: null },
			transcript: { present: true, outcome: null, at: null, scope: 'activity',
				text: null, segments: [], held_by_versions: [1], override: null }
		} as Partial<SourceView>),
		'draft'
	);
	for (const key of ['therapist_source', 'transcript']) {
		expect(screen.getByTestId(`source-${key}`).textContent).toContain(
'Here on equipment you control. Whether this stays is settled when you sign.'
);
		expect(screen.getByTestId(`source-${key}`).textContent).not.toContain('Kept on equipment');
	}
});

test('a signed note still says Kept', async () => {
	await open(view(), 'signed');
	expect(screen.getByTestId('source-therapist_source').textContent).toContain(
'Kept on equipment you control.'
);
});

test('a closed panel drops its cache rather than re-fetching, and re-reads on the next expand', async () => {
	// Opt-in is load-bearing: getSource returns the capture text and the transcript, so an
	// invalidation that eagerly re-fetched would turn a read she asked for into an automatic one.
	await open(view());
	expect(getSource).toHaveBeenCalledTimes(1);
	await fireEvent.click(screen.getByTestId('source-panel-toggle')); // collapse

	ui.bumpSourceRevision();
	await new Promise((r) => setTimeout(r, 0)); // let any effect flush
	expect(getSource).toHaveBeenCalledTimes(1); // NOT re-fetched while closed

	await fireEvent.click(screen.getByTestId('source-panel-toggle')); // expand
	await waitFor(() => expect(getSource).toHaveBeenCalledTimes(2));
});

test('changing activityId never renders the previous activity source state', async () => {
	// NoteView mutates `id` in place on amend while this component stays mounted, so the cache
	// has to be keyed on its own subject — a revision signal alone would not catch this.
	const a1 = view({
		therapist_source: { present: true, outcome: null, at: null, scope: 'chain',
			text: 'FIRST VERSION TEXT', segments: [], held_by_versions: [], override: null }
	} as Partial<SourceView>);
	const a2 = view({
		therapist_source: { present: false, outcome: 'never_existed', at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: [], override: null }
	} as Partial<SourceView>);

	getSource.mockResolvedValue(a1);
	const { rerender } = render(SourcePanel, { activityId: 'a1', status: 'signed' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	await screen.findByText('Kept on equipment you control.');

	getSource.mockResolvedValue(a2);
	await rerender({ activityId: 'a2', status: 'draft' });

	await waitFor(() =>
		expect(screen.getByTestId('source-therapist_source').textContent).toMatch(
			/Nothing was typed or dictated/
		)
	);
	expect(screen.queryByText('Kept on equipment you control.')).toBeNull();
	expect(getSource).toHaveBeenLastCalledWith('a2');
});

test('a slow response for a superseded activity never overwrites the fresher one', async () => {
	// Regression guard for the fetchSeq check in `load()`. Every other test uses
	// `mockResolvedValue`, which always settles in call order, so nothing else exercises
	// out-of-order arrival. Without the guard, a1's slow read landing AFTER a2's already
	// rendered would clobber `view` with a1's stale payload and stamp `loadedFor` with a1's
	// token — and since `loadedFor` is not itself a tracked effect dependency, nothing would
	// correct the panel until some unrelated activityId/revision change happened to fire again.
	const a1 = view({
		therapist_source: { present: true, outcome: null, at: null, scope: 'chain',
			text: 'FIRST VERSION TEXT', segments: [], held_by_versions: [], override: null }
	} as Partial<SourceView>);
	const a2 = view({
		therapist_source: { present: false, outcome: 'never_existed', at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: [], override: null }
	} as Partial<SourceView>);

	let resolveA1: (v: SourceView) => void = () => {};
	getSource.mockImplementation((id: string) =>
		id === 'a1' ? new Promise<SourceView>((resolve) => { resolveA1 = resolve; }) : Promise.resolve(a2)
	);

	const { rerender } = render(SourcePanel, { activityId: 'a1', status: 'signed' });
	// Opens the panel, kicking off a1's read — deliberately left unresolved.
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));

	// The activity changes (the amend path) before a1's read ever comes back. a2's read is
	// immediate, so it lands first.
	await rerender({ activityId: 'a2', status: 'draft' });
	await waitFor(() =>
		expect(screen.getByTestId('source-therapist_source').textContent).toMatch(
			/Nothing was typed or dictated/
		)
	);

	// NOW a1's read finally lands — stale, out of order, after the fresher one already rendered.
	resolveA1(a1);
	await new Promise((r) => setTimeout(r, 0)); // let the (would-be) update flush

	// Still a2's state. If the fetchSeq guard were removed, this would read
	// "Kept on equipment you control." with a1's text instead.
	expect(screen.getByTestId('source-therapist_source').textContent).toMatch(
		/Nothing was typed or dictated/
	);
	expect(screen.queryByText('Kept on equipment you control.')).toBeNull();
	expect(screen.queryByText('FIRST VERSION TEXT')).toBeNull();
});

test('an expanded body collapses on a token change, even when the new payload is also present', async () => {
	// Regression guard for `bodyOpen = {}` in the invalidation effect — the SECOND opt-in gate.
	// `present: true` on BOTH payloads is deliberate: with a2 absent the body could not render
	// regardless of the reset, and the test would pass even with the line deleted.
	const a1 = view({
		therapist_source: { present: true, outcome: null, at: null, scope: 'chain',
			text: 'a1 notes', segments: [], held_by_versions: [], override: null },
		transcript: { present: true, outcome: null, at: null, scope: 'activity',
			text: null, segments: [{ text: 'a1 transcript', corrected: false }], held_by_versions: [], override: null }
	} as Partial<SourceView>);
	const a2 = view({
		therapist_source: { present: false, outcome: 'never_existed', at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: [], override: null },
		transcript: { present: true, outcome: null, at: null, scope: 'activity',
			text: null, segments: [{ text: 'a2 transcript', corrected: false }], held_by_versions: [], override: null }
	} as Partial<SourceView>);

	getSource.mockResolvedValue(a1);
	const { rerender } = render(SourcePanel, { activityId: 'a1', status: 'signed' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	await fireEvent.click(await screen.findByTestId('source-transcript-view'));
	expect(screen.getByTestId('source-transcript-body').textContent).toContain('a1 transcript');

	getSource.mockResolvedValue(a2);
	await rerender({ activityId: 'a2', status: 'signed' });
	// Landmark for "the new (also-present) payload has landed": therapist_source differs between
	// a1 and a2, so waiting on it also waits past the point where bodyOpen would need resetting.
	await waitFor(() =>
		expect(screen.getByTestId('source-therapist_source').textContent).toMatch(
			/Nothing was typed or dictated/
		)
	);

	expect(screen.queryByTestId('source-transcript-body')).toBeNull();
	expect(screen.getByTestId('source-transcript-view').textContent).toBe('View');
});

// Superseded by the draft-scoped delete slice (2026-08-01): "My own notes" now offers Delete on
// a draft too (see the tests below this one). The transcript is the one that still does not —
// covered here with a present transcript so the assertion is not vacuous.
test('a draft still offers no delete button for the transcript', async () => {
	getSource.mockResolvedValue(
		view({
			transcript: {
				present: true, outcome: 'kept', at: null, scope: 'activity',
				text: null, segments: [{ text: 'said aloud', corrected: false }], held_by_versions: []
			}
		})
	);
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	await screen.findByTestId('source-transcript');
	expect(screen.queryByTestId('source-transcript-delete')).toBeNull();
});

test('an absent source offers no delete button', async () => {
	await open(view({
		therapist_source: {
			present: false, outcome: 'never_existed', at: null, scope: 'chain',
			text: null, segments: [], held_by_versions: []
		}
	}));
	await screen.findByTestId('source-therapist_source');
	expect(screen.queryByTestId('source-therapist_source-delete')).toBeNull();
});

test('the therapist-source confirmation uses the singular "amendment" for exactly one', async () => {
	await open(view({ chain: { position: 2, length: 2 } }));
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	const confirm = await screen.findByTestId('source-confirm');
	expect(confirm.textContent).toMatch(/this note and its 1 amendment\b/i);
	expect(confirm.textContent).not.toMatch(/1 amendments/i);
});

test('each delete button names what it destroys, for a screen reader', async () => {
	await open(view({
		transcript: {
			present: true, outcome: 'kept', at: null, scope: 'activity',
			text: null, segments: [{ text: 'client said something', corrected: false }], held_by_versions: [1]
		}
	}));
	expect(
		screen.getByTestId('source-therapist_source-delete').getAttribute('aria-label')
	).toMatch(/my own notes/i);
	expect(screen.getByTestId('source-transcript-delete').getAttribute('aria-label')).toMatch(
		/session transcripts/i
	);
});

// A delete that fails while the user has retargeted the confirmation to a different source must
// never render its error next to the OTHER source's dialog — that would tell her the wrong
// deletion failed, which is exactly the class of false claim this panel exists to prevent.
test('a delete that fails after being retargeted does not misattribute the error to the new target', async () => {
	await open(view({
		transcript: {
			present: true, outcome: 'kept', at: null, scope: 'activity',
			text: null, segments: [{ text: 'client said something', corrected: false }], held_by_versions: [1]
		}
	}));
	let rejectTherapistDelete: (e: unknown) => void = () => {};
	deleteSource.mockImplementationOnce(
		() =>
			new Promise((_resolve, reject) => {
				rejectTherapistDelete = reject;
			})
	);
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	await fireEvent.click(screen.getByTestId('source-confirm-yes'));
	// The therapist-source delete is now in flight, unresolved. Try to retarget to the
	// transcript's confirmation while it's pending.
	await fireEvent.click(screen.getByTestId('source-transcript-delete'));
	rejectTherapistDelete(new Error('nope'));
	await waitFor(() => expect(screen.getByTestId('source-delete-error')).toBeTruthy());
	const confirm = screen.getByTestId('source-confirm');
	// The failure belongs to the therapist-source delete, not the transcript one — the visible
	// dialog must still be (or again be) the therapist-source confirmation, never the
	// transcript's, and the error must not be shown alongside a claim that the transcript
	// deletion is what failed.
	expect(confirm.textContent).not.toMatch(/recording and transcript/i);
	expect(confirm.textContent).toMatch(/can't be checked against what you originally wrote/i);
});

test('a draft offers the three-state override for her own notes', async () => {
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	expect(await screen.findByTestId('source-retention-inherit')).toBeTruthy();
	expect(screen.getByTestId('source-retention-keep')).toBeTruthy();
	expect(screen.getByTestId('source-retention-delete')).toBeTruthy();
});

test('a signed note offers no override — the decision is already made', async () => {
	await open(view());
	await screen.findByTestId('source-therapist_source');
	expect(screen.queryByTestId('source-retention-keep')).toBeNull();
});

test('choosing an override sends only that field', async () => {
	setActivityRetention.mockResolvedValue({});
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	await fireEvent.click(await screen.findByTestId('source-retention-delete'));
	expect(setActivityRetention).toHaveBeenCalledWith('a1', { retain_therapist_source: false });
});

test('a failed save reverts the radio and says the setting is unchanged', async () => {
	setActivityRetention.mockRejectedValue(new Error('nope'));
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	const del = (await screen.findByTestId('source-retention-delete')) as HTMLInputElement;
	await fireEvent.click(del);
	await waitFor(() => expect(screen.getByTestId('source-retention-error')).toBeTruthy());
	expect(del.checked).toBe(false);
	expect((screen.getByTestId('source-retention-inherit') as HTMLInputElement).checked).toBe(true);
});

test('the override states the amend cost at the point of decision', async () => {
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	const fieldset = await screen.findByTestId('source-retention');
	expect(fieldset.textContent).toMatch(/checked against what you originally wrote/i);
});

// Fix wave, Important 1. This paragraph promised a check that `amend_checkable`
// (api/app/retention.py) does not perform on a recorded session: it is
// `has_therapist_text AND NOT transcript_derived`, so keeping her own notes does not make a
// recorded note's amendment checkable — and the marker shipped in this same slice would then say
// so out loud, contradicting the promise she acted on. Full-string equality on both, never a
// partial `toContain`: the copy IS the deliverable, and a string wrapped across source lines
// carries its literal newlines and tabs into the DOM, which only a full match catches.
test('a typed note still promises the check, word for word', async () => {
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	const hint = await screen.findByTestId('source-retention-amend');
	expect(hint.textContent?.trim()).toBe(
		'Keeping this lets a later amendment be checked against what you originally wrote — without it, amendments still work, just unchecked, and the note says so.'
	);
});

test('a recorded note promises no check, and names no cause for it', async () => {
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft', transcriptDerived: true });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	const hint = await screen.findByTestId('source-retention-amend');
	expect(hint.textContent?.trim()).toBe(
		"Keeping this won't let a later amendment be checked against the material this note was written from — amendments still work, just unchecked, and the note says so."
	);
	// The flag is false for several different reasons; naming one would be false for the others.
	expect(hint.textContent).not.toMatch(/recording|recorded|transcript|deleted|removed|gone/i);
	// Calm — nothing has gone wrong, and the choice she is being offered is still hers.
	expect(hint.className).not.toMatch(/terracotta/);
});

test('the recorded-note wording is still linked to the fieldset for assistive tech', async () => {
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft', transcriptDerived: true });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	const fieldset = await screen.findByTestId('source-retention');
	const ids = (fieldset.getAttribute('aria-describedby') ?? '').split(/\s+/).filter(Boolean);
	const text = ids.map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
	expect(text).toMatch(/won't let a later amendment be checked/i);
});

// Review round 2, Finding 2: the hint and the amend-cost paragraph must be programmatically
// linked to the fieldset via aria-describedby, matching ProfileEditor's shape — otherwise a
// screen-reader user lands on "Delete when I sign" with no announcement that choosing it means a
// later amendment "can't be checked against what you originally wrote".
test('the retention fieldset links its hint and amend cost via aria-describedby', async () => {
	getSource.mockResolvedValue(view());
	render(SourcePanel, { activityId: 'a1', status: 'draft' });
	await fireEvent.click(screen.getByTestId('source-panel-toggle'));
	const fieldset = await screen.findByTestId('source-retention');
	const ids = (fieldset.getAttribute('aria-describedby') ?? '').split(/\s+/).filter(Boolean);
	expect(ids.length).toBeGreaterThan(0);
	const text = ids.map((id) => document.getElementById(id)?.textContent ?? '').join(' ');
	expect(text).toMatch(/stays after you sign/i);
	expect(text).toMatch(/checked against what you originally wrote/i);
});

// --- Fix wave, M8: the transient error strings belong to the payload that was dropped ------------

test('a delete error does not survive an invalidation beside a freshly re-read panel', async () => {
	await open(view());
	deleteSource.mockRejectedValue(new Error('nope'));
	await fireEvent.click(screen.getByTestId('source-therapist_source-delete'));
	await fireEvent.click(screen.getByTestId('source-confirm-yes'));
	expect(await screen.findByTestId('source-delete-error')).toBeTruthy();

	// Something else changes the source state (a sign purge, a bulk delete elsewhere). The panel
	// re-reads — and "Couldn't delete that. Nothing was removed" reports on an act that is no
	// longer what is on screen.
	getSource.mockResolvedValue(
		view({
			therapist_source: {
				present: false, outcome: 'purged_at_sign', at: '2026-07-30T10:00:00Z',
				scope: 'chain', text: null, segments: [], held_by_versions: []
			}
		} as Partial<SourceView>)
	);
	ui.bumpSourceRevision();

	await waitFor(() =>
		expect(screen.getByTestId('source-therapist_source').textContent).toMatch(/deleted when you signed/i)
	);
	expect(screen.queryByTestId('source-delete-error')).toBeNull();
});

// M9's `++fetchSeq` cannot be tested in isolation (a closed panel renders nothing, and the next
// expand re-reads on the token mismatch either way), but the `loading = false` that has to
// accompany it CAN be: with `fetchSeq` invalidated, the superseded read's `finally` is gated and
// never fires, so without this reset `toggle()`'s `!loading` refuses to re-read and the panel
// asserts "Loading…" indefinitely.
// Draft-scoped delete (2026-08-01). "My own notes" becomes deletable on a draft; the transcript
// deliberately does not (it has its own pre-approval escape hatch, and it is what a recorded note
// was drafted FROM).
test('a draft offers Delete for My own notes and NOT for the transcript', async () => {
	await open(
		view({
			transcript: {
				present: true, outcome: 'kept', at: null, scope: 'activity',
				text: null, segments: [{ text: 'said aloud', corrected: false }], held_by_versions: []
			}
		}),
		'draft'
	);

	expect(await screen.findByTestId('source-therapist_source-delete')).toBeTruthy();
	expect(screen.queryByTestId('source-transcript-delete')).toBeNull();
});

test('the draft confirm names the blast radius, the amend cost, and what survives', async () => {
	await open(view(), 'draft');
	await fireEvent.click(await screen.findByTestId('source-therapist_source-delete'));

	const text = screen.getByTestId('source-panel').textContent ?? '';
	expect(text).toContain('my own notes for this note');
	expect(text).toContain("can't be checked against what you originally wrote");
	// The draft-only half: the note she is writing is not what this destroys.
	expect(text).toContain('The note you have drafted stays');
});

test('after the delete the panel shows the receipt and drops the sign-time control', async () => {
	await open(
		view({
			therapist_source: {
				present: false, outcome: 'deleted_on_demand', at: '2026-08-01T12:00:00Z',
				scope: 'chain', text: null, segments: [], held_by_versions: []
			}
		}),
		'draft'
	);

	await waitFor(() =>
		expect(screen.getByTestId('source-panel').textContent).toContain('You deleted this on')
	);
	// Nothing is left to decide at sign, so the control that decides it must go.
	expect(screen.queryByTestId('source-retention')).toBeNull();
});

test('a draft with nothing typed yet KEEPS the sign-time control', async () => {
	// The other side of the pair: absence alone must not hide it — she may be about to type.
	await open(
		view({
			therapist_source: {
				present: false, outcome: null, at: null, scope: 'chain',
				text: null, segments: [], held_by_versions: []
			}
		}),
		'draft'
	);

	expect(await screen.findByTestId('source-retention')).toBeTruthy();
});

test('a read superseded while the panel is closed does not strand it on "Loading…"', async () => {
	let resolveFirst: (v: SourceView) => void = () => {};
	getSource.mockImplementationOnce(
		() => new Promise((resolve) => { resolveFirst = resolve as (v: SourceView) => void; })
	);
	render(SourcePanel, { activityId: 'a1', status: 'signed' });

	await fireEvent.click(screen.getByTestId('source-panel-toggle')); // expand: read in flight
	expect(screen.getByText('Loading…')).toBeTruthy();

	await fireEvent.click(screen.getByTestId('source-panel-toggle')); // collapse mid-flight
	ui.bumpSourceRevision(); // a sign purge / bulk delete lands before it resolves
	await new Promise((r) => setTimeout(r, 0)); // let the effect flush

	getSource.mockResolvedValue(view());
	resolveFirst(view()); // the superseded read lands — its gated `finally` cannot fire
	await new Promise((r) => setTimeout(r, 0));

	await fireEvent.click(screen.getByTestId('source-panel-toggle')); // re-expand
	await waitFor(() => expect(screen.queryByText('Loading…')).toBeNull());
	expect((await screen.findByTestId('source-therapist_source')).textContent).toMatch(/kept/i);
});
