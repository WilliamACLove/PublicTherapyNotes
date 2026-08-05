// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Typed wrappers for `/v1/activities` (see `services/api/app/activities.py` + `schemas.py`). */

import { httpJson, httpNdjsonStream, httpVoid, type GenEvent } from './http';
export type { GenEvent };

/** Note formats the UI is allowed to offer (`EXPOSED_FORMATS` in `generation/formats.py`). */
export const NOTE_FORMATS = ['PIRP', 'SOAP'] as const;
export type NoteFormat = (typeof NOTE_FORMATS)[number];

export type ActivityStatus = 'draft' | 'signed' | 'amended';

/** Mirrors `quotation_verification.stage` (`services/api/app/models.py`). */
export type QuotationStage = 'exact' | 'tolerant' | 'judge';

/** Mirrors `quotation_verification.result`. */
export type QuotationResult = 'verified' | 'partial' | 'unverified';

/** ADR-0005's four-state trust-pill gate. `grey` ⇔ `counts.total === 0` — never inferred. */
export type PillState = 'green' | 'yellow' | 'red' | 'grey';

/**
 * One citation-ledger row: a claim attributed to the client, and how (if at all) it
 * checked out. `confidence` mirrors `quotation_verification.confidence`
 * (`services/api/app/models.py`), which is a `String(16)`, NOT a number: exact/tolerant
 * stages store a numeric-looking string like `"1.00"`/`"0.95"`, but the judge stage
 * stores a categorical label — `"high"`/`"medium"`/`"low"` — or `null`. Callers must
 * parse with `Number(...)` + `Number.isFinite(...)` rather than assume numeric.
 */
export interface VerificationAttribution {
	claim_text: string;
	source_ref: string | null;
	stage: QuotationStage;
	result: QuotationResult;
	confidence: string | null;
}

export interface VerificationCounts {
	total: number;
	verified: number;
	partial: number;
	unverified: number;
}

/** `verification` on an activity GET (`app/verification_view.py::assemble_verification`). */
export interface VerificationView {
	pill_state: PillState;
	counts: VerificationCounts;
	attributions: VerificationAttribution[];
}

/** Mirrors `safety_detection.category` (`services/api/app/generation/safety.py::CATEGORIES`). */
export type SafetyCategory =
	| 'suicidal_ideation'
	| 'homicidal_ideation'
	| 'self_harm'
	| 'plan_means_intent'
	| 'abuse_disclosure'
	| 'risk_to_others';

/**
 * ADR-0005 honesty discipline applied to safety (FR-SAFE): `none` never means "safe" — it
 * means nothing was detected. `incomplete` is its own state (the local model failed and the
 * lexicon floor also found nothing) — never silently folded into `none`. `not-checked` is
 * the same discipline applied to `amend`: when the source text `amend` scans is empty (the
 * therapist didn't keep it, or it's a recorded note whose transcript lives elsewhere — this
 * state does NOT say which), the deterministic lexicon floor never ran at all, which is a
 * different fact from "ran and found nothing" and must render as its own grey state, not
 * `none`. See `app/safety_view.py::safety_receipt_state`.
 */
export type SafetyReceiptState = 'none' | 'reviewed' | 'needs-review' | 'incomplete' | 'not-checked';

/**
 * One safety-detection row (`services/api/app/models.py::SafetyDetection`). `span_text` is
 * VERBATIM source text (FR-SAFE-3) — never paraphrased or summarized client-side.
 */
export interface SafetyDetectionView {
	id: string;
	category: SafetyCategory;
	span_text: string;
	in_note: boolean;
	acknowledged: boolean;
}

export interface SafetyCounts {
	total: number;
	acknowledged: number;
	not_in_note: number;
}

/** `safety` on an activity GET (`app/safety_view.py::assemble_safety`). */
export interface SafetyView {
	receipt_state: SafetyReceiptState;
	/**
	 * Independent of `receipt_state` (`app/safety_view.py::assemble_safety`): the model
	 * pass failed and no manual review has been recorded yet. This is the source of truth
	 * for the Sign gate and the review-acknowledge affordance — `receipt_state` alone
	 * would mask the incomplete scan whenever the deterministic lexicon floor still found
	 * detections (it resolves to `needs-review`/`reviewed` off the rows in that case, never
	 * bare `incomplete`), which is exactly the dead-end this flag exists to prevent.
	 */
	scan_incomplete: boolean;
	counts: SafetyCounts;
	detections: SafetyDetectionView[];
}

/**
 * The subset of `activity.provenance` the UI reads (written by `generate` from the
 * gateway's X-TN-* headers, see `services/api/app/activities.py`). `provenance` is a
 * loose `Record<string, unknown>` on the wire; this safe-coerces the fields the trust
 * receipt needs and returns `null` when it's absent/malformed (→ the receipt's honest
 * pending state, never a guessed one).
 */
export interface Provenance {
	provider: string;
	egress: boolean;
	entities_redacted: number;
	tier: number;
	model?: string;
}

/** Validate a raw provenance record (fail-safe: malformed -> null, never a false green). */
export function readProvenanceValue(p: unknown): Provenance | null {
	if (!p || typeof p !== 'object') return null;
	const rec = p as Record<string, unknown>;
	if (typeof rec.provider !== 'string' || typeof rec.egress !== 'boolean') return null;
	return {
		provider: rec.provider,
		egress: rec.egress,
		entities_redacted: typeof rec.entities_redacted === 'number' ? rec.entities_redacted : 0,
		tier: typeof rec.tier === 'number' ? rec.tier : 1,
		model: typeof rec.model === 'string' ? rec.model : undefined
	};
}

/**
 * A generation that died after the de-identified note had already left (written by
 * `_record_failed_attempt`, api). Deliberately NOT folded into `Provenance`: `ai_draft` still
 * holds whatever the last SUCCESSFUL run produced, so these two describe different subjects —
 * the text on screen, and an attempt that produced none of it. The receipt says each true thing
 * about its own subject rather than letting one overwrite the other.
 *
 * The api only writes this when the gateway positively reported egress, so its presence alone
 * means material left; there is no `egress: false` variant to guard against.
 */
export interface AttemptedEgress {
	provider: string;
	entities_redacted: number;
	tier: number;
}

/** Read a failed post-egress attempt. Fail-safe in the honest direction: a malformed blob
 *  returns null (no claim), never a fabricated one. */
export function readAttemptedEgress(p: unknown): AttemptedEgress | null {
	if (!p || typeof p !== 'object') return null;
	const raw = (p as Record<string, unknown>).last_attempt;
	if (!raw || typeof raw !== 'object') return null;
	const rec = raw as Record<string, unknown>;
	if (rec.outcome !== 'no_response' || rec.egress !== true) return null;
	if (typeof rec.provider !== 'string') return null;
	return {
		provider: rec.provider,
		entities_redacted: typeof rec.entities_redacted === 'number' ? rec.entities_redacted : 0,
		tier: typeof rec.tier === 'number' ? rec.tier : 1
	};
}

/** What a note's provenance blob says about whether a model ran, and where.
 *
 *  Both directions are determined POSITIVELY, never by a parse failure:
 *   - generation markers present  -> a model ran (say where, or say the record is too old to say)
 *   - no markers at all           -> no model ran on this version
 *  Treating a failed parse as "no model ran" would report a note that went to the cloud as never
 *  processed. `amends_id` is NOT the discriminator: `generate` spreads the existing provenance
 *  (services/api/app/activities.py:309), so a REGENERATED amendment carries both. */
export type ProvenanceRead =
	| { kind: 'generated'; value: Provenance }
	| { kind: 'no-generation' }
	| { kind: 'no-record' };

/**
 * Keys `generate` writes and `amend` does not. Any one of them means a model ran.
 *
 * NOTE: `provenance_map` is deliberately excluded even though `generate` writes it —
 * `amend` ALSO writes it (`services/api/app/activities.py`'s `amend`, via the same
 * `provenance_map(...)` helper, deterministically from the copied note text, no model
 * involved). Including it here would misclassify every plain (non-regenerated) amendment
 * as `no-record` instead of `no-generation`.
 */
const GENERATION_MARKERS = ['model', 'prompt_version', 'paradigm'] as const;

export function readProvenanceState(p: unknown): ProvenanceRead {
	const value = readProvenanceValue(p);
	if (value) return { kind: 'generated', value };
	if (p && typeof p === 'object') {
		const rec = p as Record<string, unknown>;
		if (GENERATION_MARKERS.some((k) => rec[k] !== undefined)) return { kind: 'no-record' };
	}
	return { kind: 'no-generation' };
}

/** Did `amend` have the original material to check against? `null` = no stamp, which makes NO
 *  claim: every amendment created before retention slice 3 lacks the key, and inventing either
 *  verdict for those would be a false claim on a signed clinical record. */
export function readAmendGroundTruth(p: unknown): boolean | null {
	if (!p || typeof p !== 'object') return null;
	const amend = (p as Record<string, unknown>).amend;
	if (!amend || typeof amend !== 'object') return null;
	const v = (amend as Record<string, unknown>).checked_against_original;
	return typeof v === 'boolean' ? v : null;
}

export interface Activity {
	id: string;
	client_id: string;
	type: string;
	status: ActivityStatus;
	inputs: Record<string, unknown> | null;
	ai_draft: string | null;
	final_content: string | null;
	provenance: Record<string, unknown> | null;
	/**
	 * Only populated on `GET /activities/{id}` (the endpoint that joins
	 * `quotation_verification` rows and assembles the pill); `create`,
	 * `sign`, and `amend` responses leave this `null` even though the
	 * activity may have real verification rows — callers that need it after
	 * those calls must re-fetch. See `NoteView.svelte`'s `refreshVerification`.
	 */
	verification?: VerificationView | null;
	/**
	 * Only populated on `GET /activities/{id}` — same reason as `verification` above
	 * (`app/activities.py::get_one` joins `safety_detection` rows and assembles this via
	 * `assemble_safety`). `create`/`generate`/`sign`/`amend` responses leave this `null`.
	 * See `NoteView.svelte`'s `refreshSafety`.
	 */
	safety?: SafetyView | null;
	format: string | null;
	minimum_inference_tier: number;
	/**
	 * True once an approved session transcript fed this note's generation (survives sign and
	 * amend — `services/api/app/models.py::Activity.transcript_derived`). The mindmap picker
	 * reads it to keep the recorded-session cloud pin (NFR-SEC-1) honest in the UI; the server
	 * refuses cloud regardless. Optional: older cached payloads may omit it — treat as false.
	 */
	transcript_derived?: boolean;
	/**
	 * Can an amendment of this note be checked against the material it was written from?
	 * Only `GET /activities/{id}` computes it; `undefined` means "not computed here" and must
	 * render nothing — never a reassurance (spec §5).
	 */
	amend_checkable?: boolean | null;
	created_at: string;
	updated_at: string;
}

export interface ActivityCreateInput {
	client_id: string;
	type: string;
	format: NoteFormat;
	inputs?: Record<string, unknown>;
}

export function createActivity(payload: ActivityCreateInput): Promise<Activity> {
	return httpJson<Activity>('/api/activities', { method: 'POST', body: JSON.stringify(payload) });
}

export function getActivity(id: string): Promise<Activity> {
	return httpJson<Activity>(`/api/activities/${id}`);
}

export function listActivities(clientId: string): Promise<Activity[]> {
	return httpJson<Activity[]>(`/api/activities?client_id=${encodeURIComponent(clientId)}`);
}

/** Pure URL builder for the generate endpoint — encodes an optional `?model=` tag. */
export function generateUrl(activityId: string, model?: string): string {
	const base = `/api/activities/${activityId}/generate`;
	return model ? `${base}?model=${encodeURIComponent(model)}` : base;
}

/** Streams typed generation events ({type:'chunk'|'error'}). Persists server-side on success. */
export function generate(activityId: string, model?: string): AsyncGenerator<GenEvent> {
	return httpNdjsonStream(generateUrl(activityId, model), { method: 'POST' });
}

export function saveDraft(id: string, finalContent: string): Promise<Activity> {
	return httpJson<Activity>(`/api/activities/${id}`, {
		method: 'PUT',
		body: JSON.stringify({ final_content: finalContent })
	});
}

/** Persist the capture inputs onto an EXISTING draft. Recorded-session flow: the activity is
 * created at record-START (the recording binds to it), so generate must reuse it — this PUT
 * carries the typed capture text/date/location onto that activity before generating. */
export function updateActivityInputs(
	id: string,
	inputs: Record<string, unknown>
): Promise<Activity> {
	return httpJson<Activity>(`/api/activities/${id}`, {
		method: 'PUT',
		body: JSON.stringify({ inputs })
	});
}

export function sign(id: string): Promise<Activity> {
	return httpJson<Activity>(`/api/activities/${id}/sign`, { method: 'POST' });
}

export function amend(id: string): Promise<Activity> {
	return httpJson<Activity>(`/api/activities/${id}/amend`, { method: 'POST' });
}

/** Marks one safety detection reviewed (`app/activities.py::acknowledge_safety`). */
export function acknowledgeSafety(activityId: string, detectionId: string): Promise<{ acknowledged: boolean }> {
	return httpJson(`/api/activities/${activityId}/safety/${detectionId}/acknowledge`, { method: 'POST' });
}

/**
 * Records a manual review when the safety scan itself was incomplete
 * (`app/activities.py::acknowledge_safety_review`) — this is the Sign gate's escape hatch for
 * `receipt_state === 'incomplete'`, distinct from acknowledging an individual detection.
 */
export function acknowledgeSafetyReview(activityId: string): Promise<{ review_acknowledged: boolean }> {
	return httpJson(`/api/activities/${activityId}/safety/acknowledge-review`, { method: 'POST' });
}

/** Over-/under-call feedback on safety detections (`app/safety_feedback.py`). Write-only —
 * never changes detection/gate state; the detector never reads it (never-auto-suppress). */
export interface SafetyFeedbackIn {
	kind: 'over_call' | 'under_call';
	detection_id?: string;
	span_text?: string;
	category?: SafetyCategory;
}

export function reportSafetyFeedback(activityId: string, body: SafetyFeedbackIn): Promise<unknown> {
	return httpJson(`/api/activities/${activityId}/safety/feedback`, {
		method: 'POST',
		body: JSON.stringify(body)
	});
}

/** One prompt/response call in the model audit trail (`app/audit_view.py` / `models.py::ModelCall`). */
export interface ModelAuditCall {
	label: string;
	egress: boolean;
	provider: string;
	tier: number;
	sent: string;
	response: string;
	raw_response: string | null;
	substitutions: { placeholder: string; replacement: string }[];
	entities_redacted: number;
}

/** `GET /activities/{id}/audit` — `cleared` once the activity's audit rows have been purged. */
export interface ModelAuditView {
	// 'cleared' — signed; the audit was purged at sign. 'unavailable' — still a draft, but no
	// audit is stored (never generated, or its source was deleted on demand); distinct from
	// 'cleared' because the server can't name a sign that never happened. See services/api
	// app/activities.py get_audit.
	status: 'available' | 'cleared' | 'unavailable';
	calls: ModelAuditCall[];
}

export function getAudit(id: string): Promise<ModelAuditView> {
	return httpJson<ModelAuditView>(`/api/activities/${id}/audit`);
}

/** Deletes an activity (`DELETE /activities/{id}` → `204 No Content`). Uses `httpVoid` because
 * `httpJson` would throw parsing the empty 204 body as JSON. */
export function deleteActivity(id: string): Promise<void> {
	return httpVoid(`/api/activities/${id}`, { method: 'DELETE' });
}

/** What actually happened to one source kind (`services/api/app/retention.py`). `null` means
 *  nothing was ever recorded — the note was signed before the stamp existed. Never guess. */
export type SourceOutcome =
	| 'kept'
	| 'purged_at_sign'
	| 'deleted_on_demand'
	| 'never_existed'
	| 'discarded_at_review';

export interface SourceSide {
	/** Read from disk. The authority for what is here; `outcome` only explains an absence. */
	present: boolean;
	outcome: SourceOutcome | null;
	/** ISO timestamp, only on the three outcomes that destroyed something. */
	at: string | null;
	/** 'chain' — one copy per amendment version; 'activity' — belongs to this version alone. */
	scope: 'chain' | 'activity';
	text: string | null;
	/** Retained transcript lines. `corrected` is her own edit on the review screen — the archive
	 *  marks it so machine output and human correction never read as one block. */
	segments: { text: string; corrected: boolean }[];
	/** 1-indexed chain positions holding a recording. */
	held_by_versions: number[];
	/** The per-session override itself (distinct from `present`/`outcome`, which describe what
	 *  actually happened): `null` means inherit the client/workspace default. This is the only
	 *  place a component can read the current override to set a radio's initial state —
	 *  `ActivityOut` doesn't expose it (`services/api/app/schemas.py::SourceSideView`). Optional
	 *  here (the real API always sends `true`/`false`/`null`) so existing test fixtures that
	 *  predate this field don't all need updating; components treat an absent value the same as
	 *  `null` (inherit). */
	override?: boolean | null;
}

export interface SourceView {
	chain: { position: number; length: number };
	therapist_source: SourceSide;
	transcript: SourceSide;
}

export function getSource(activityId: string): Promise<SourceView> {
	return httpJson<SourceView>(`/api/activities/${activityId}/source`);
}

/** Per-session retention override. An explicit `null` means inherit; omitting a field leaves
 *  it alone (`app/activities.py::set_activity_retention`). */
export function setActivityRetention(
	id: string,
	patch: { retain_therapist_source?: boolean | null; retain_transcript?: boolean | null }
): Promise<Activity> {
	return httpJson<Activity>(`/api/activities/${id}/retention`, {
		method: 'PUT',
		body: JSON.stringify(patch)
	});
}

/** Destroys one source kind for the whole amendment chain it's scoped to
 *  (`DELETE /activities/{id}/source/{kind}`, `services/api/app/activities.py`). 409s on a
 *  draft, on nothing-to-delete, or on a transcript with no recording of its own — callers
 *  must only offer this when `SourcePanel`'s own gate (`status !== 'draft' && s.present`)
 *  already holds, and must surface a rejection rather than assume success. */
export function deleteSource(
	activityId: string,
	kind: 'therapist_source' | 'transcript'
): Promise<void> {
	return httpVoid(`/api/activities/${activityId}/source/${kind}`, { method: 'DELETE' });
}
