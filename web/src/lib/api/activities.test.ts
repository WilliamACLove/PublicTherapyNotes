// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { describe, it, test, expect, vi } from 'vitest';
import { generateUrl, getAudit, deleteActivity, readProvenanceState, readAmendGroundTruth, readAttemptedEgress } from './activities';

describe('generateUrl', () => {
	it('appends an encoded model query param', () => {
		expect(generateUrl('abc', 'gpt-oss:120b-cloud')).toBe(
			'/api/activities/abc/generate?model=gpt-oss%3A120b-cloud'
		);
	});
	it('omits the query when no model is given', () => {
		expect(generateUrl('abc')).toBe('/api/activities/abc/generate');
	});
});

test('getAudit GETs the audit endpoint', async () => {
	const spy = vi
		.spyOn(globalThis, 'fetch')
		.mockResolvedValue(new Response(JSON.stringify({ status: 'available', calls: [] }), { status: 200 }));
	await getAudit('abc');
	expect(spy.mock.calls[0][0]).toBe('/api/activities/abc/audit');
	spy.mockRestore();
});

test('deleteActivity DELETEs the activity', async () => {
	const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }));
	await deleteActivity('abc');
	expect(spy.mock.calls[0][0]).toBe('/api/activities/abc');
	expect((spy.mock.calls[0][1] as RequestInit).method).toBe('DELETE');
	spy.mockRestore();
});

test('a full generation record reads as generated', () => {
	const r = readProvenanceState({ provider: 'anthropic', egress: true, entities_redacted: 3, tier: 4 });
	expect(r.kind).toBe('generated');
});

test('a record with no generation markers at all reads as no-generation', () => {
	// What `amend` writes: it runs no model (activities.py:513-518).
	expect(readProvenanceState({ amends_id: 'x', provenance_map: {}, safety: {} }).kind)
		.toBe('no-generation');
	// A never-generated note has no provenance at all.
	expect(readProvenanceState(null).kind).toBe('no-generation');
	expect(readProvenanceState(undefined).kind).toBe('no-generation');
});

test('generation markers without egress keys read as no-record, never as no-generation', () => {
	// A pre-receipt record. Reporting this as "no model ran" would be a false claim about a
	// note that may well have gone to the cloud.
	expect(readProvenanceState({ model: 'gemma4:12b', prompt_version: 3, provenance_map: {} }).kind)
		.toBe('no-record');
});

test('a regenerated amendment is generated, not no-generation', () => {
	// `generate` SPREADS the existing provenance (activities.py:309), so a regenerated
	// amendment carries amends_id AND the generation keys. A model really did run on it.
	const r = readProvenanceState({
		amends_id: 'x', provenance_map: {}, model: 'claude', provider: 'anthropic',
		egress: true, entities_redacted: 1, tier: 4
	});
	expect(r.kind).toBe('generated');
	expect(r.kind === 'generated' && r.value.egress).toBe(true);
});

test('reads an explicit false, an explicit true, and makes no claim otherwise', () => {
	expect(readAmendGroundTruth({ amend: { checked_against_original: false } })).toBe(false);
	expect(readAmendGroundTruth({ amend: { checked_against_original: true } })).toBe(true);
	// Pre-slice-3 amendments have no `amend` key. They must make NO claim — an unstamped
	// record is a record with no information, and inventing either verdict would be false.
	expect(readAmendGroundTruth({ amends_id: 'x' })).toBeNull();
	expect(readAmendGroundTruth(null)).toBeNull();
	expect(readAmendGroundTruth({ amend: {} })).toBeNull();
});

// --- readAttemptedEgress: a generation that died after the note had already left --------------
// Fail-safe in the HONEST direction. Every rejection below returns null, which renders as no
// claim at all; the api only writes this key when the gateway positively reported egress, so
// anything that does not match that exact shape is a blob we should not be narrating from.

test('a real failed attempt is read', () => {
	const a = readAttemptedEgress({
		last_attempt: { outcome: 'no_response', egress: true, provider: 'anthropic', tier: 4, entities_redacted: 3 }
	});
	expect(a).toEqual({ provider: 'anthropic', entities_redacted: 3, tier: 4 });
});

test('no last_attempt key at all -> no claim', () => {
	expect(readAttemptedEgress({ provider: 'local', egress: false })).toBeNull();
	expect(readAttemptedEgress(null)).toBeNull();
	expect(readAttemptedEgress('nonsense')).toBeNull();
});

test('an attempt that did NOT egress is never narrated as one that did', () => {
	// The api does not write this shape; if some future writer did, the receipt must not
	// announce an egress to a therapist when nothing left. Refusals live here.
	expect(readAttemptedEgress({
		last_attempt: { outcome: 'no_response', egress: false, provider: 'local', tier: 1, entities_redacted: 0 }
	})).toBeNull();
});

test('a different outcome is not assumed to be a failure', () => {
	expect(readAttemptedEgress({
		last_attempt: { outcome: 'succeeded', egress: true, provider: 'anthropic', tier: 4, entities_redacted: 3 }
	})).toBeNull();
});

test('a missing provider makes no claim rather than inventing one', () => {
	expect(readAttemptedEgress({
		last_attempt: { outcome: 'no_response', egress: true, tier: 4, entities_redacted: 3 }
	})).toBeNull();
});

test('malformed counts coerce to the honest zero, never NaN', () => {
	const a = readAttemptedEgress({
		last_attempt: { outcome: 'no_response', egress: true, provider: 'anthropic', tier: null, entities_redacted: 'three' }
	});
	expect(a).toEqual({ provider: 'anthropic', entities_redacted: 0, tier: 1 });
});
