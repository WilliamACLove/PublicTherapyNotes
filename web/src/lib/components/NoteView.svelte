<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * The note, from streaming through sign-off. `CaptureForm` owns capture
	 * -> create -> stream and hands this component the activity id plus the
	 * live-accumulating text; from there this component owns the rest of
	 * the lifecycle itself:
	 *
	 *  - **Streaming** (`generating`): read-only, blocks fill in live (as
	 *    before Task 10).
	 *  - **Draft, done generating**: inline-editable, autosaving (debounced
	 *    `saveDraft`, same 600ms pattern as `ProfileEditor`) — a primary
	 *    Sign flushes any pending edit and calls `sign()`.
	 *  - **Signed**: read-only again, with an Amend action that calls
	 *    `amend()` (server returns a fresh draft activity copied from this
	 *    one) and switches this component over to editing that new draft
	 *    in place.
	 *
	 * `CaptureForm` always tears this component down (drops `activityId` to
	 * null) before standing up a new one for a fresh generation or a client
	 * switch, so the internal `id`/`content`/`status` below only need to
	 * seed from props once at mount, not react to them changing underneath.
	 * Amend is the one transition that happens *within* a mounted instance
	 * — handled by swapping `id`/`content`/`status` in place rather than
	 * waiting on a prop change that `CaptureForm` doesn't know to make.
	 */
	import { onDestroy } from 'svelte';
	import {
		Loader,
		Check,
		Clock,
		TriangleAlert,
		Lock,
		RotateCcw,
		Copy,
		CircleDashed
	} from '@lucide/svelte';
	import {
		saveDraft,
		sign,
		amend,
		getActivity,
		deleteActivity,
		acknowledgeSafety,
		acknowledgeSafetyReview,
		reportSafetyFeedback,
		readProvenanceState,
		readAttemptedEgress,
		readAmendGroundTruth,
		type ActivityStatus,
		type VerificationView,
		type SafetyView,
		type ProvenanceRead,
		type AttemptedEgress
	} from '$lib/api/activities';
	import { getClient } from '$lib/api/client';
	import { DEFAULT_FRAMEWORK } from '$lib/api/mindmap';
	import { ApiError } from '$lib/api/http';
	import { ui } from '$lib/stores/ui.svelte';
	import { toBlocks } from '$lib/note-blocks';
	import { toPlainText, toHtml } from '$lib/note-export';
	import TrustReceipt from './TrustReceipt.svelte';
	import SafetyBanner from './SafetyBanner.svelte';
	import ModelAudit from './ModelAudit.svelte';
	import SourcePanel from './SourcePanel.svelte';
	import Mindmap from './Mindmap.svelte';

	let {
		activityId,
		note,
		generating,
		initialStatus = 'draft',
		cloudDisabled = false,
		onAmended
	}: {
		activityId: string;
		note: string;
		generating: boolean;
		initialStatus?: ActivityStatus;
		/** NFR-SEC-1: the caller already knows this note has a recording (CaptureForm's live
		 * `rec`) or is transcript-derived (OpenActivity's payload) — forwarded to the mindmap
		 * picker so its cloud options honestly read "unavailable for recorded sessions".
		 * OR-ed below with the server's own `transcript_derived` once the activity re-fetch
		 * lands, so the pin holds even when the caller couldn't know yet. */
		cloudDisabled?: boolean;
		onAmended?: (newId: string) => void;
	} = $props();

	/**
	 * Inline uncertainty marks (FR-GEN-9) — a rendering-only overlay behind
	 * the editable textarea, computed fresh on every render from `content` +
	 * `verification` by **text match**, never stored offsets: robust to
	 * autosave edits, mirroring how `provenance_map` segments are matched
	 * server-side. `computeMarkRanges`/`toSegments` are pure functions over
	 * strings — they never touch `content` itself, so there is no code path
	 * by which mark markup can end up in the value `oninput` mutates, that
	 * `saveDraft`/`sign` persist, or that becomes the signed export. See the
	 * template comment above the backdrop `<div>` for the rendering side of
	 * that guarantee, and `inline-marks.spec.ts` for the test that proves it.
	 *
	 * This is the *attribution* axis (is this claim backed by the record?),
	 * deliberately visually distinct (dashed-red vs. solid-yellow underline,
	 * its own color pair) from the separate, not-yet-built *provenance* axis
	 * (model-invented vs. session-sourced text, also FR-GEN-9) — see ADR-0005
	 * on why the two stay orthogonal signals rather than collapsing into one.
	 *
	 * These marks are *review flags only* — they tell the clinician which
	 * spans to look at, nothing more. They deliberately carry no per-claim
	 * rationale (no `title`/tooltip): the textarea overlay this backdrop
	 * sits under (see the template comment below) covers the whole note and
	 * intercepts every pointer event, so a `title` attribute here can never
	 * actually surface on hover — it would just be an inert affordance that
	 * looks interactive but isn't. The real per-claim rationale (method,
	 * source, or "not in record") lives in the citation ledger
	 * (`TrustReceipt.svelte`'s `citation-ledger`), which is keyboard-
	 * accessible and always available on expand — that's the one place this
	 * data is actually reachable, not a hover a clinician would never find.
	 */
	interface MarkRange {
		start: number;
		end: number;
		kind: 'unverified' | 'partial';
	}

	function computeMarkRanges(text: string, verification: VerificationView | null): MarkRange[] {
		if (!verification) return [];
		const candidates: MarkRange[] = [];
		for (const a of verification.attributions) {
			if (a.result === 'verified' || !a.claim_text) continue; // only uncertain claims are surfaced
			const start = text.indexOf(a.claim_text);
			if (start === -1) continue; // edited away since generation — nothing to mark
			candidates.push({
				start,
				end: start + a.claim_text.length,
				kind: a.result === 'unverified' ? 'unverified' : 'partial'
			});
		}
		// Earliest match wins on overlap (e.g. one claim_text contains
		// another) — ledger order otherwise, longest-first within a start.
		// Note this *drops* the later-starting range entirely rather than
		// clipping it to the non-overlapping remainder — two genuinely
		// different claims whose text happens to overlap will surface only
		// the earlier one as a mark. Low likelihood (claim texts are model
		// output, not usually substrings of each other) and the dropped
		// claim's own rationale is still in the citation ledger regardless,
		// so this is a documented gap, not a silent data loss.
		candidates.sort((a, b) => a.start - b.start || b.end - a.end);
		const ranges: MarkRange[] = [];
		let cursor = -1;
		for (const r of candidates) {
			if (r.start < cursor) continue;
			ranges.push(r);
			cursor = r.end;
		}
		return ranges;
	}

	interface MarkSegment {
		text: string;
		kind: 'unverified' | 'partial' | null;
	}

	function toSegments(text: string, ranges: MarkRange[]): MarkSegment[] {
		const segments: MarkSegment[] = [];
		let pos = 0;
		for (const r of ranges) {
			if (r.start > pos) segments.push({ text: text.slice(pos, r.start), kind: null });
			segments.push({ text: text.slice(r.start, r.end), kind: r.kind });
			pos = r.end;
		}
		if (pos < text.length) segments.push({ text: text.slice(pos), kind: null });
		return segments;
	}

	// Internal working state, seeded from props at mount — a deliberate
	// one-time seed (see the comment above), not a missed reactivity case.
	// svelte-ignore state_referenced_locally
	let id = $state(activityId);
	// svelte-ignore state_referenced_locally
	let content = $state(note);
	// svelte-ignore state_referenced_locally
	let noteStatus = $state<ActivityStatus>(initialStatus);

	let autosaveStatus = $state<'idle' | 'saving' | 'saved' | 'error'>('idle');
	let autosaveError = $state<string | null>(null);
	let signStatus = $state<'idle' | 'signing' | 'error'>('idle');
	let signError = $state<string | null>(null);
	let amendStatus = $state<'idle' | 'amending' | 'error'>('idle');
	let amendError = $state<string | null>(null);
	let deleteStatus = $state<'idle' | 'confirming' | 'deleting' | 'error'>('idle');
	let deleteError = $state<string | null>(null);
	let copyStatus = $state<'idle' | 'copied' | 'error'>('idle');
	let copying = $state(false); // in-flight guard, mirrors amendStatus === 'amending' — disables the button so a double-click can't fire a second concurrent write
	let copyTimer: ReturnType<typeof setTimeout> | undefined;

	// The streamed `generate()` response only yields note text — the API
	// only assembles `verification` (the citation ledger + four-state pill,
	// ADR-0005) on `GET /activities/{id}`, since it's derived from
	// `quotation_verification` rows on read (`assemble_verification`), not
	// stored on the activity itself. So once generation finishes (or an
	// amend hands us a *new* activity id, whose own rows were written
	// server-side but not returned inline — see `activities.ts`'s comment
	// on `Activity.verification`), a follow-up fetch is how `TrustReceipt`
	// gets real data instead of staying on its honest "still checking" line.
	let verification = $state<VerificationView | null>(null);
	/** `null` until the activity fetch lands — the ONLY state the receipt may call "Checking…". */
	let provenanceState = $state<ProvenanceRead | null>(null);
	/** Set when the activity fetch FAILED. `provenanceState` is `null` either way, but the two are
	 * not the same thing: `verificationFetchedFor` below latches per (id, source revision) and is
	 * never cleared on failure, so a failed read is not retried for that subject on its own —
	 * only a genuinely new subject re-reads. "Subject" is `${id}:${ui.sourceRevision}`, so a source
	 * change DOES re-read: the terminal claim below is "this read failed and nothing is currently
	 * retrying it", never "it will never be retried". Rendering it as the pending "Checking…" line
	 * would leave the receipt permanently asserting an action that is not happening, which is the
	 * defect this branch removed from amended notes. Threaded to `TrustReceipt` so the failure gets
	 * its own honest, terminal, clock-free line. */
	let provenanceUnavailable = $state(false);
	/** A generation that died AFTER the de-identified note had already left. Read separately from
	 * `provenanceState` because it is a claim about a DIFFERENT subject: that state describes the
	 * text on screen, this describes an attempt that produced none of it. Both can be true at once
	 * (a note drafted locally, then a failed cloud regeneration), and the receipt must not let
	 * either silence the other — dropping this one would leave a note whose material reached the
	 * cloud reading "stayed on equipment you control". */
	let attemptedEgress = $state<AttemptedEgress | null>(null);
	/** `${id}:${ui.sourceRevision}` of the newest read requested — NOT the id alone.
	 *
	 * The source state is not fixed for the life of a note: `SourcePanel` is mounted on this same
	 * signed note with a working delete, and signing runs the retention purge. Both change the
	 * server's answer to `amend_checkable`, and a latch on the id alone left the notice showing
	 * the pre-delete answer — so she could delete the capture from the panel below and amend with
	 * no warning at all, which is the one thing the notice exists to prevent. `ui.sourceRevision`
	 * is the existing shared invalidation signal for exactly this (every surface showing source
	 * state already consumes it, and `SourcePanel` already bumps it on a successful delete), so
	 * folding it into the latch re-reads on the delete AND on the sign-time purge, with no new
	 * plumbing and — crucially — no extra `getSource` call: `getActivity` carries the flag, while
	 * `getSource` would return the capture text and the client's verbatim transcript. */
	let verificationFetchedFor: string | null = null;
	// Server-truth for the recorded-session cloud pin, read off the same activity fetch —
	// fail-safe direction: stays false (no extra restriction claimed) until the fetch lands;
	// the `cloudDisabled` prop covers the pre-fetch window when the caller already knows.
	let transcriptDerived = $state(false);
	// `null` = not computed / not yet fetched. The notice renders on an explicit `false` only.
	let amendCheckable = $state<boolean | null>(null);
	// `null` = no stamp = no claim. Reset on amend/teardown like the other per-activity reads.
	let amendGroundTruth = $state<boolean | null>(null);

	async function refreshVerification(forId: string, sourceRevision: number) {
		const token = `${forId}:${sourceRevision}`;
		if (verificationFetchedFor === token) return;
		verificationFetchedFor = token;
		try {
			const activity = await getActivity(forId);
			// Superseded by an amend/teardown, or by a newer source revision whose own read is
			// already in flight — the latch only ever holds the newest requested token, so an
			// older response can never overwrite a fresher one's answer.
			if (id !== forId || verificationFetchedFor !== token) return;
			verification = activity.verification ?? null;
			provenanceState = readProvenanceState(activity.provenance);
			attemptedEgress = readAttemptedEgress(activity.provenance);
			provenanceUnavailable = false;
			transcriptDerived = activity.transcript_derived ?? false;
			amendCheckable = activity.amend_checkable ?? null;
			amendGroundTruth = readAmendGroundTruth(activity.provenance);
		} catch {
			if (id !== forId || verificationFetchedFor !== token) return;
			verification = null; // honest neutral rather than a silent stale badge
			provenanceState = null; // a FAILED fetch is genuinely unknown, not "no model ran"
			attemptedEgress = null; // unknown too — the unavailable line already makes no claim
			provenanceUnavailable = true; // ...and not pending either — not retried for THIS subject
			amendCheckable = null; // unknown again — makes no claim
			amendGroundTruth = null; // unknown again — makes no claim
		}
	}

	// The same story as `verification` above, for the safety banner (P0-2): the API only
	// assembles `safety` on `GET /activities/{id}` (`app/activities.py::get_one` joins
	// `safety_detection` rows), so a follow-up fetch is how `SafetyBanner` gets real data.
	let safety = $state<SafetyView | null>(null);
	let safetyFetchedFor: string | null = null;

	// Fail-safe Sign gate (P0 robustness): whether the safety fetch for the CURRENT `id` has
	// ever landed successfully. `safety` starts `null` and only becomes real data once this
	// flips `true` — Sign must not read as available while that's still unknown (in flight,
	// or permanently unknown after a fetch error), only once a scan result — even a genuinely
	// safety-free `'none'` — has actually come back. `safetyError` exists purely so the
	// disabled-Sign copy can tell "still checking" apart from "the check itself failed."
	let safetyLoaded = $state(false);
	let safetyError = $state(false);

	// Optimistic same-click feedback only — NOT the Sign gate's source of truth. The gate
	// itself keys on the server's `safety.scan_incomplete` (see `signBlockedBySafety` below),
	// which flips to `false` once `refetchSafetyNow` lands after `acknowledgeSafetyReview`
	// succeeds. This local bit just lets `SafetyBanner` show "Manual review recorded"
	// immediately, before that refetch resolves, rather than a beat of stale UI.
	let reviewAcknowledged = $state(false);

	async function refreshSafety(forId: string) {
		if (safetyFetchedFor === forId) return;
		safetyFetchedFor = forId;
		safetyLoaded = false;
		safetyError = false;
		try {
			const activity = await getActivity(forId);
			if (id !== forId) return; // superseded by an amend/teardown mid-fetch
			safety = activity.safety ?? null;
			safetyLoaded = true;
		} catch {
			if (id !== forId) return;
			safety = null; // honest neutral rather than a silent stale banner
			safetyError = true; // stays !safetyLoaded — Sign keeps blocking, see signBlockedBySafety
		}
	}

	// Acknowledging a detection (or an incomplete-scan review) changes server state that
	// `refreshSafety`'s once-per-id guard would otherwise mask on the next call — this
	// clears the guard first so the post-acknowledge fetch always goes to the network.
	async function refetchSafetyNow(forId: string) {
		safetyFetchedFor = null;
		await refreshSafety(forId);
	}

	async function handleAcknowledgeSafetyDetection(detectionId: string) {
		await acknowledgeSafety(id, detectionId);
		await refetchSafetyNow(id);
	}

	async function handleAcknowledgeSafetyReview() {
		await acknowledgeSafetyReview(id);
		reviewAcknowledged = true;
		await refetchSafetyNow(id);
	}

	// Under-call: always-available (not gated by `safety`/the banner's own visibility) so the
	// highest-value case — the scan missed everything, so `SafetyBanner` never renders at all —
	// is still reachable. Write-only feedback; never changes `safety`/the sign gate.
	let underCallOpen = $state(false);
	let underCallText = $state('');
	let underCallBusy = $state(false);
	let underCallDone = $state(false);
	async function submitUnderCall() {
		if (underCallBusy || underCallText.trim().length === 0) return;
		underCallBusy = true;
		try {
			await reportSafetyFeedback(id, { kind: 'under_call', span_text: underCallText.trim() });
			underCallDone = true;
			underCallText = '';
		} catch {
			/* non-blocking */
		} finally {
			underCallBusy = false;
		}
	}

	// Fires once generation settles (and again whenever `id` moves to a new
	// activity, e.g. after an amend) — `refreshVerification`/`refreshSafety`'s
	// own guards keep this from re-fetching the same id twice.
	// ...and again when the SOURCE state changes under a note that is already open (a delete from
	// the panel below, the purge that runs at sign): `amend_checkable` is a fact about material
	// that can disappear while this component stays mounted, and the notice's whole job is to warn
	// BEFORE the amend click. Read unconditionally so the effect tracks it even while generating.
	$effect(() => {
		const sourceRevision = ui.sourceRevision;
		if (!generating) {
			void refreshVerification(id, sourceRevision);
			void refreshSafety(id);
		}
	});

	// Mindmap Slice 5b: the note's client framework preset, threaded down to `<Mindmap>` so its
	// category select offers the right vocabulary. Self-fetched (mirrors `ProfileEditor`'s own
	// `getClient` effect) keyed on `ui.selectedClientId` rather than passed as a prop, since
	// neither `CaptureForm` nor `OpenActivity` currently load the full `Client` record — both
	// only ever mount this component for the currently-selected client's own activities. Graceful
	// fallback to the default preset while loading, on error, or with no client selected; the
	// category select's union with a node's own current category keeps it valid regardless.
	let clientFramework = $state(DEFAULT_FRAMEWORK);
	$effect(() => {
		const cid = ui.selectedClientId;
		if (!cid) {
			clientFramework = DEFAULT_FRAMEWORK;
			return;
		}
		let cancelled = false;
		getClient(cid)
			.then((c) => {
				if (!cancelled) clientFramework = c.mindmap_framework ?? DEFAULT_FRAMEWORK;
			})
			.catch(() => {
				if (!cancelled) clientFramework = DEFAULT_FRAMEWORK;
			});
		return () => {
			cancelled = true;
		};
	});

	// The Sign button's gate (mirrors the server's own 409 checks in `sign()`, see
	// `app/activities.py`, so the UI never lets her attempt a blocked sign): blocked while
	// any detection is unacknowledged, or while `safety.scan_incomplete` is true — OR,
	// fail-safe, while the safety fetch hasn't successfully landed at all yet. Without
	// `!safetyLoaded` here, `safety` sitting at its initial `null` (the async GET is still
	// in flight) or permanently `null` after a fetch error would both read as "nothing to
	// review" and render Sign enabled on a P0 safety surface — the server's 409 would still
	// catch a real submit, but the UI must never invite that attempt. A genuinely
	// safety-free note isn't blocked forever: a successful fetch returning
	// `receipt_state === 'none'` sets `safetyLoaded = true`, and this clears.
	//
	// `scan_incomplete` (not `receipt_state === 'incomplete'`) is the gate's source of
	// truth: when the model pass fails but the deterministic lexicon floor still caught a
	// detection, `receipt_state` resolves off the rows (`needs-review`/`reviewed`), never
	// bare `incomplete` — gating on `receipt_state` alone would let Sign enable the moment
	// every row was acknowledged, even though the scan itself never finished. The server's
	// own 409 (`app/activities.py::sign`) checks the same underlying fact independently of
	// `receipt_state`, so this mirrors it exactly rather than the client-only
	// `reviewAcknowledged` bit, which only exists for optimistic same-click feedback.
	let signBlockedBySafety = $derived(
		!safetyLoaded ||
			(safety != null && (safety.receipt_state === 'needs-review' || safety.scan_incomplete))
	);

	let saveTimer: ReturnType<typeof setTimeout> | undefined;

	// `CaptureForm` tears this component down (see the module comment above)
	// well before a 600ms debounce can elapse if the clinician edits then
	// immediately switches client or generates again — without this, the
	// pending `setTimeout` still fires from a dead closure and calls
	// `saveDraft` against an activity this component no longer represents.
	// Mirrors `ProfileEditor`'s `resetSaveState`, just via unmount instead of
	// a client-switch effect.
	onDestroy(() => {
		clearTimeout(saveTimer);
		clearTimeout(copyTimer);
	});

	// Mirrors the live stream while it's running; once `generating` drops,
	// this stops reading `note` (the effect no longer depends on it) and
	// `content` becomes the independently-editable working copy.
	$effect(() => {
		if (generating) content = note;
	});

	let editable = $derived(!generating && noteStatus === 'draft');
	// A8: only an amended-away (superseded, read-only historical) note hides SafetyBanner's
	// interactive controls — draft and the current signed note are unaffected.
	let superseded = $derived(noteStatus === 'amended');
	let blocks = $derived(toBlocks(content));

	// Overlay-only — see the `computeMarkRanges` doc comment above.
	let markRanges = $derived(editable ? computeMarkRanges(content, verification) : []);
	let markSegments = $derived(toSegments(content, markRanges));

	// Keeps the invisible backdrop's text scrolled in lockstep with the real
	// textarea so a mark's underline stays under the word it belongs to once
	// the note is long enough to scroll internally.
	let noteScrollTop = $state(0);
	let noteScrollLeft = $state(0);
	function onNoteScroll(e: Event) {
		const el = e.currentTarget as HTMLTextAreaElement;
		noteScrollTop = el.scrollTop;
		noteScrollLeft = el.scrollLeft;
	}

	function onEdit() {
		autosaveStatus = 'idle';
		if (saveTimer) clearTimeout(saveTimer);
		saveTimer = setTimeout(flushSave, 600);
	}

	function flushSaveNow() {
		if (saveTimer) clearTimeout(saveTimer);
		saveTimer = undefined;
		return flushSave();
	}

	async function flushSave() {
		saveTimer = undefined;
		if (noteStatus !== 'draft') return;
		const savingId = id;
		autosaveStatus = 'saving';
		try {
			await saveDraft(savingId, content);
			if (id !== savingId) return; // superseded by an amend mid-save
			autosaveStatus = 'saved';
			autosaveError = null;
		} catch (err) {
			if (id !== savingId) return;
			autosaveStatus = 'error';
			autosaveError = err instanceof ApiError ? err.message : "Couldn't save.";
		}
	}

	async function onSign() {
		if (!editable || signStatus === 'signing') return;
		const signingId = id;
		signStatus = 'signing';
		try {
			// Flush first so Sign never persists a stale server copy while a
			// debounced autosave is still in flight.
			await flushSaveNow();
			if (id !== signingId) return;
			const activity = await sign(signingId);
			if (id !== signingId) return;
			content = activity.final_content ?? content;
			noteStatus = 'signed';
			autosaveStatus = 'idle';
			signStatus = 'idle';
			signError = null;
			ui.bumpNotesRevision();
			// Sign runs the retention purge server-side. Both signals fire: the note SET changed
			// (status draft -> signed) and so did the SOURCE state (the capture may be gone).
			ui.bumpSourceRevision();
		} catch (err) {
			if (id !== signingId) return;
			signStatus = 'error';
			signError = err instanceof ApiError ? err.message : "Couldn't sign this note.";
		}
	}

	async function onAmend() {
		if (noteStatus !== 'signed' || amendStatus === 'amending') return;
		const amendingId = id;
		amendStatus = 'amending';
		try {
			const activity = await amend(amendingId);
			id = activity.id;
			content = activity.final_content ?? activity.ai_draft ?? '';
			noteStatus = 'draft';
			verification = null; // stale until the `$effect` above re-fetches for the new id
			provenanceState = null; // same — re-read for the new id, never inherits the prior version's resolved state
			attemptedEgress = null; // same — an attempt against the PRIOR version says nothing about this one
			provenanceUnavailable = false; // the new id's own read has not failed — it has not happened yet
			amendCheckable = null; // unknown again — makes no claim
			amendGroundTruth = null; // unknown again — makes no claim
			safety = null; // same — re-fetched for the new id
			safetyLoaded = false; // re-block Sign immediately, not just once the re-fetch's own guard flips it
			safetyError = false;
			reviewAcknowledged = false; // amend writes scan_status "lexicon_only" or (retention slice 1) "not_run" server-side — never "model_unavailable", so scan_incomplete is always false on a fresh amend
			underCallOpen = false; // reset per-activity — feedback on the prior activity id doesn't belong on the new one
			underCallText = '';
			underCallBusy = false;
			underCallDone = false;
			autosaveStatus = 'idle';
			amendStatus = 'idle';
			amendError = null;
			ui.bumpNotesRevision();
			onAmended?.(activity.id);
		} catch (err) {
			amendStatus = 'error';
			amendError = err instanceof ApiError ? err.message : "Couldn't create an amendment.";
		}
	}

	async function onDelete() {
		if (deleteStatus === 'idle') {
			deleteStatus = 'confirming';
			return;
		}
		if (deleteStatus !== 'confirming') return;
		deleteStatus = 'deleting';
		try {
			await deleteActivity(id);
			ui.bumpNotesRevision();
			ui.bumpSourceRevision(); // deleting the draft destroys its inputs with it
			ui.selectActivity(null);
		} catch (err) {
			deleteStatus = 'error';
			deleteError = err instanceof ApiError ? err.message : "Couldn't delete this draft.";
		}
	}

	// Copy the signed note to the clipboard as rich text (bold headings) with a
	// clean plain-text fallback. The payload is built from `content` only — never
	// from the review overlay or trust receipt. Fallback chain is availability-
	// based (rich write -> plain writeText); any rejection -> honest error state
	// (never a silent no-op, never a false "Copied"). Both deployment targets are
	// secure contexts (localhost:3001, prod HTTPS), so the async Clipboard API is
	// available; the fallback covers older/edge browsers.
	async function copyNote() {
		if (copying) return;
		copying = true;
		const plain = toPlainText(content);
		const html = toHtml(content);
		try {
			if (navigator.clipboard?.write && typeof ClipboardItem !== 'undefined') {
				const item = new ClipboardItem({
					'text/plain': new Blob([plain], { type: 'text/plain' }),
					'text/html': new Blob([html], { type: 'text/html' })
				});
				await navigator.clipboard.write([item]);
			} else if (navigator.clipboard?.writeText) {
				await navigator.clipboard.writeText(plain);
			} else {
				throw new Error('clipboard unavailable');
			}
			copyStatus = 'copied';
			clearTimeout(copyTimer);
			copyTimer = setTimeout(() => (copyStatus = 'idle'), 2000);
		} catch {
			copyStatus = 'error';
		} finally {
			copying = false;
		}
	}
</script>

<div class="flex flex-col gap-3" data-testid="note-view" data-note-status={noteStatus}>
	{#if !generating}
		<SafetyBanner
			{safety}
			{reviewAcknowledged}
			readonly={superseded}
			onAcknowledgeDetection={handleAcknowledgeSafetyDetection}
			onAcknowledgeReview={handleAcknowledgeSafetyReview}
			onReportOverCall={async (detectionId) => {
				await reportSafetyFeedback(id, { kind: 'over_call', detection_id: detectionId });
			}}
		/>

		<!--
			Under-call: placed immediately after `SafetyBanner` so it's available even when the
			banner itself is hidden — the banner only renders when the scan found something
			(detections or an incomplete scan), so "the scan missed everything" is exactly the
			case where this control is the only way to report a miss. Shown whenever there's a
			current note `id` (always true post-mount), independent of `safety`'s value.
		-->
		{#if id}
			<div class="mt-2" data-testid="safety-undercall">
				{#if !underCallOpen}
					<button
						type="button"
						class="text-xs text-ink-faint underline decoration-dotted hover:text-ink-muted"
						data-testid="safety-undercall-open"
						onclick={() => (underCallOpen = true)}
					>
						Did the safety scan miss a statement? Report it
					</button>
				{:else}
					<div class="flex flex-col gap-2 rounded-lg border border-hairline bg-panel px-3 py-2.5">
						<textarea
							data-testid="safety-undercall-input"
							bind:value={underCallText}
							placeholder="Paste the statement the scan missed…"
							class="min-h-16 rounded border border-hairline bg-paper p-2 text-sm"
						></textarea>
						<div class="flex items-center gap-2">
							<button
								type="button"
								disabled={underCallBusy || underCallText.trim().length === 0}
								data-testid="safety-undercall-submit"
								onclick={submitUnderCall}
								class="rounded-md border border-hairline bg-panel px-3 py-1.5 text-xs font-medium text-ink-muted hover:border-sage hover:text-sage disabled:opacity-60"
							>
								{underCallBusy ? 'Sending…' : underCallDone ? 'Reported — thank you' : 'Report missed statement'}
							</button>
							<button
								type="button"
								class="text-xs text-ink-faint hover:text-ink-muted"
								onclick={() => {
									underCallOpen = false;
									underCallText = '';
								}}>Cancel</button
							>
						</div>
					</div>
				{/if}
			</div>
		{/if}
	{/if}

	<!-- Width (2026-08-01): the reading column is ONE measure (~38rem, ~77 characters) so nothing
	     is ragged, and clinical prose stays at a length the therapist can check line-by-line against
	     her record. The mindmap graph alone breaks out of it — see the wrapper further down. -->
	<div class="flex flex-col gap-4 rounded-xl border border-hairline bg-panel p-5">
		<div class="flex items-center justify-between">
			<span class="text-xs font-medium tracking-wide text-ink-muted uppercase">Generated note</span>

			{#if generating}
				<span class="flex items-center gap-1.5 text-xs text-sage" data-testid="note-generating">
					<Loader class="h-3 w-3 animate-spin" aria-hidden="true" />
					Writing…
				</span>
			{:else if noteStatus === 'signed'}
				<span class="flex items-center gap-1.5 text-xs font-medium text-sage" data-testid="note-signed-badge">
					<Lock class="h-3 w-3" aria-hidden="true" />
					Signed
				</span>
			{:else if noteStatus === 'amended'}
				<span class="flex items-center gap-1.5 text-xs text-ink-faint" data-testid="note-superseded-badge">
					<Lock class="h-3 w-3" aria-hidden="true" />
					Superseded
				</span>
			{:else}
				<span class="flex h-4 items-center gap-1 text-xs" data-testid="note-autosave-status">
					{#if autosaveStatus === 'saving'}
						<Loader class="h-3 w-3 animate-spin text-ink-faint" aria-hidden="true" />
						<span class="text-ink-faint">Saving…</span>
					{:else if autosaveStatus === 'saved'}
						<Check class="h-3 w-3 text-sage" aria-hidden="true" />
						<span class="text-sage">Saved</span>
					{:else if autosaveStatus === 'error'}
						<TriangleAlert class="h-3 w-3 text-terracotta" aria-hidden="true" />
						<span class="text-terracotta">{autosaveError ?? "Couldn't save"}</span>
					{/if}
				</span>
			{/if}
		</div>

		{#if !content && !generating}
			<p class="text-sm text-ink-faint">The note will appear here once generated.</p>
		{:else if editable}
			<div
				class="relative min-h-64 w-full overflow-hidden rounded-lg border border-hairline bg-paper focus-within:ring-2 focus-within:ring-sage"
			>
				<!--
					Review-only decoration layer, painted *behind* the textarea and
					built from `markSegments` (text-match over `content`, see the
					`computeMarkRanges` comment above `toBlocks`) — never the other
					way around. The text here is fully transparent (`text-transparent`);
					only a marked span's underline/tint paints, showing through the
					textarea's own transparent background right under its real,
					opaque text. Nothing in this subtree is part of the editable
					value: `bind:value={content}` below is the only thing autosave,
					sign, and the signed export ever read.

					Deliberately no `title`/tooltip on the mark spans below: this
					backdrop is `pointer-events-none` and the real, opaque
					`<textarea>` sits on top of the whole note, capturing every
					pointer event — a hover affordance here could never actually
					fire, so we don't fake one. The mark itself is the review flag
					(which spans to look at); the per-claim rationale (method,
					source, or "not in record") lives in the citation ledger
					(`TrustReceipt`'s `citation-ledger` below, expand the trust
					receipt), which is genuinely reachable.
				-->
				<div
					class="pointer-events-none absolute inset-0 overflow-hidden px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-transparent"
					style="transform: translate({-noteScrollLeft}px, {-noteScrollTop}px)"
					aria-hidden="true"
					data-testid="note-marks-backdrop"
					>{#each markSegments as seg, i (i)}{#if seg.kind}<span
								class="border-b-2 {seg.kind === 'unverified'
									? 'border-dashed border-terracotta bg-terracotta-soft/50'
									: 'border-solid border-ochre bg-ochre-soft/50'}"
								data-testid="inline-mark"
								data-mark={seg.kind}>{seg.text}</span
							>{:else}{seg.text}{/if}{/each}</div
				>
				<textarea
					bind:value={content}
					oninput={onEdit}
					onblur={flushSaveNow}
					onscroll={onNoteScroll}
					class="relative z-10 min-h-64 w-full resize-y bg-transparent px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-ink focus:outline-none"
					data-testid="note-editor"
				></textarea>
			</div>
		{:else}
			<div class="flex flex-col gap-3 text-sm leading-relaxed text-ink">
				{#each blocks as block, i (i)}
					<div>
						{#if block.heading}
							<h3 class="mb-0.5 font-display text-sm font-semibold text-sage-dark">{block.heading}</h3>
						{/if}
						<p class="whitespace-pre-wrap">{block.body}{#if generating && i === blocks.length - 1}<span
									class="ml-0.5 inline-block h-3.5 w-[2px] translate-y-0.5 animate-pulse bg-sage align-middle"
									data-testid="note-cursor"
								></span>{/if}</p>
					</div>
				{/each}
			</div>
		{/if}

		{#if noteStatus === 'draft' && content}
			<p class="text-xs text-ink-faint" data-testid="ai-disclaimer">
				AI can make mistakes — review before signing.
			</p>
		{/if}

		{#if content && !generating}
			<div class="flex items-center justify-between gap-3">
				{#if noteStatus === 'draft'}
					<div class="flex flex-col gap-1.5">
						<button
							type="button"
							disabled={content.trim().length === 0 || signStatus === 'signing' || signBlockedBySafety}
							onclick={onSign}
							class="flex items-center gap-1.5 rounded-md bg-sage px-4 py-2 text-sm font-medium text-panel transition-colors hover:bg-sage-dark disabled:opacity-60"
							data-testid="sign-button"
						>
							{#if signStatus === 'signing'}
								<Loader class="h-4 w-4 animate-spin" aria-hidden="true" />
								Signing…
							{:else}
								<Lock class="h-4 w-4" aria-hidden="true" />
								Sign
							{/if}
						</button>
						{#if signBlockedBySafety}
							{#if !safetyLoaded && safetyError}
								<p
									class="flex items-center gap-1 text-xs text-terracotta"
									data-testid="sign-safety-blocked-notice"
								>
									<TriangleAlert class="h-3 w-3" aria-hidden="true" />
									Couldn't check this session for safety content — reload to try again.
								</p>
							{:else if !safetyLoaded}
								<p
									class="flex items-center gap-1 text-xs text-ink-faint"
									data-testid="sign-safety-blocked-notice"
								>
									<Loader class="h-3 w-3 animate-spin" aria-hidden="true" />
									Checking the session for safety content…
								</p>
							{:else}
								<p class="flex items-center gap-1 text-xs text-ochre" data-testid="sign-safety-blocked-notice">
									<TriangleAlert class="h-3 w-3" aria-hidden="true" />
									Review the safety content above before signing.
								</p>
							{/if}
						{/if}
					</div>
					{#if signStatus === 'error'}
						<p class="flex items-center gap-1 text-xs text-terracotta" data-testid="sign-error">
							<TriangleAlert class="h-3 w-3" aria-hidden="true" />
							{signError ?? "Couldn't sign this note."}
						</p>
					{/if}
					<div class="flex items-center gap-2">
						{#if deleteStatus === 'confirming'}
							<span class="text-xs text-ink-muted">Delete this draft?</span>
							<button
								type="button"
								class="rounded-md border border-terracotta px-3 py-1.5 text-xs font-medium text-terracotta hover:bg-terracotta/10"
								data-testid="delete-draft-confirm"
								onclick={onDelete}>Delete</button
							>
							<button
								type="button"
								class="text-xs text-ink-faint hover:text-ink-muted"
								onclick={() => (deleteStatus = 'idle')}>Cancel</button
							>
						{:else}
							<button
								type="button"
								class="text-xs text-ink-faint underline decoration-dotted hover:text-terracotta"
								data-testid="delete-draft-button"
								onclick={onDelete}>Delete draft</button
							>
						{/if}
					</div>
					{#if deleteStatus === 'error'}
						<p class="flex items-center gap-1 text-xs text-terracotta" data-testid="delete-error">
							<TriangleAlert class="h-3 w-3" aria-hidden="true" />
							{deleteError ?? "Couldn't delete this draft."}
						</p>
					{/if}
				{:else if noteStatus === 'signed'}
					<div class="flex items-center gap-2">
						<button
							type="button"
							disabled={amendStatus === 'amending'}
							onclick={onAmend}
							class="flex items-center gap-1.5 rounded-md border border-hairline bg-panel px-4 py-2 text-sm font-medium text-ink-muted transition-colors hover:border-sage hover:text-sage disabled:opacity-60"
							data-testid="amend-button"
						>
							{#if amendStatus === 'amending'}
								<Loader class="h-4 w-4 animate-spin" aria-hidden="true" />
								Amending…
							{:else}
								<RotateCcw class="h-4 w-4" aria-hidden="true" />
								Amend
							{/if}
						</button>
						<button
							type="button"
							disabled={copying}
							onclick={copyNote}
							class="flex items-center gap-1.5 rounded-md border border-hairline bg-panel px-4 py-2 text-sm font-medium transition-colors hover:border-sage hover:text-sage disabled:opacity-60 {copyStatus ===
							'copied'
								? 'text-sage'
								: copyStatus === 'error'
									? 'text-terracotta'
									: 'text-ink-muted'}"
							data-testid="copy-note-button"
							data-copy-state={copyStatus}
						>
							{#if copyStatus === 'copied'}
								<Check class="h-4 w-4" aria-hidden="true" />
								Copied
							{:else if copyStatus === 'error'}
								<TriangleAlert class="h-4 w-4" aria-hidden="true" />
								Couldn't copy — select the note and copy manually
							{:else}
								<Copy class="h-4 w-4" aria-hidden="true" />
								Copy
							{/if}
						</button>
					</div>
					{#if amendCheckable === false}
						<p class="flex items-start gap-1.5 text-xs text-ink-faint" data-testid="amend-uncheckable-notice">
							<CircleDashed class="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
							<span>An amendment to this note can't be checked against the material it was written from. Amendments still work — the note will say so.</span>
						</p>
					{/if}
					{#if amendStatus === 'error'}
						<p class="flex items-center gap-1 text-xs text-terracotta" data-testid="amend-error">
							<TriangleAlert class="h-3 w-3" aria-hidden="true" />
							{amendError ?? "Couldn't create an amendment."}
						</p>
					{/if}
				{:else}
					<p class="text-xs text-ink-faint" data-testid="note-superseded-note">
						This version was superseded by a later amendment.
					</p>
				{/if}
			</div>
		{/if}
	</div>

	{#if content && !generating}
		{#if amendGroundTruth === false}
			<p class="flex items-start gap-1.5 text-xs text-ink-faint" data-testid="amend-no-ground-truth">
				<CircleDashed class="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
				<span>This version was amended without a check against the material the original note was written from.</span>
			</p>
		{/if}
		<TrustReceipt {verification} {safety} {provenanceState} {provenanceUnavailable} {attemptedEgress} />
		<ModelAudit activityId={id} />
		<!-- transcriptDerived: the panel's retention control states an amend cost that is NOT the
		     same on a recorded session (see SourcePanel's `amendCostCopy`). Same fail-safe union as
		     the mindmap pin below — the caller's own knowledge covers the window before the activity
		     re-fetch lands, and either signal alone is enough to stop promising a check. -->
		<SourcePanel
			activityId={id}
			status={noteStatus}
			transcriptDerived={cloudDisabled || transcriptDerived}
		/>
		<!-- The map BREAKS OUT of the reading column (2026-08-01). Everything else here is prose or
		     a compact receipt and belongs at the ~38rem measure; a graph is the one surface whose
		     legibility scales with width, and the identical component already gets 56rem when opened
		     client-wide (ClientMindmap) — so per-note it was rendering the same graph at two-thirds
		     the size, which is the cramped, overlapping-node view the maintainer reported.
		     `left-1/2 + -translate-x-1/2` re-centres a wider child on its narrower parent; capped
		     against the viewport so it can never force a horizontal scrollbar on a laptop.
		     Only the GRAPH may use this width: Mindmap.svelte re-caps its own prose, controls and
		     nested ModelAudit at `mx-auto max-w-[38rem]`, which — because the breakout is centred —
		     lands them on the same edges as this column. -->

		<div class="relative left-1/2 w-[56rem] max-w-[calc(100vw-3rem)] -translate-x-1/2">
			<Mindmap
				activityId={id}
				clientId={ui.selectedClientId}
				{clientFramework}
				cloudDisabled={cloudDisabled || transcriptDerived}
			/>
		</div>
	{/if}
</div>
