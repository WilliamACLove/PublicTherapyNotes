// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/** Pure helpers for the activity-history left pane (see HistoryList.svelte). */

import type { Activity } from '$lib/api/activities';

/** The id this activity amends (its superseded parent), read off the loose provenance blob, or null. */
export function amendsId(activity: Activity): string | null {
	const p = activity.provenance;
	if (!p || typeof p !== 'object') return null;
	const v = (p as Record<string, unknown>).amends_id;
	return typeof v === 'string' ? v : null;
}

/** The clinical session date (inputs.session_date) if present and non-blank, else null. */
export function sessionDate(activity: Activity): string | null {
	const inp = activity.inputs;
	if (!inp || typeof inp !== 'object') return null;
	const v = (inp as Record<string, unknown>).session_date;
	return typeof v === 'string' && v.trim() ? v : null;
}

/** The date used to sort/label a row: session date if present, else created_at. */
export function rowDate(activity: Activity): string {
	return sessionDate(activity) ?? activity.created_at;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/**
 * Format a yyyy-mm-dd (or ISO datetime) as "Jul 5, 2026" deterministically — parsed from
 * the string parts, NOT via Date/toLocaleDateString, so it's timezone- and locale-stable
 * (important for tests and for honest, unsurprising labels). Non-date input is returned as-is.
 */
export function formatSessionDate(iso: string): string {
	const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
	if (!m) return iso;
	const month = MONTHS[Number(m[2]) - 1] ?? m[2];
	const day = String(Number(m[3])); // drop any leading zero
	return `${month} ${day}, ${m[1]}`;
}

export interface HistoryChain {
	/** The current/latest activity in the chain — always draft or signed. */
	head: Activity;
	/** Superseded prior versions (always status 'amended'), newest→oldest. Empty for un-amended notes. */
	priorVersions: Activity[];
}

/**
 * Group a client's activities into amendment chains and sort them for display.
 *
 * Chains are built from `amends_id` links (an amendment points at the version it superseded).
 * A chain's HEAD is the activity no one supersedes; its prior versions are the transitive
 * `amends_id` walk from the head, newest→oldest by created_at. Heads are sorted by row date
 * (session date, else created_at) descending, tie-broken by created_at descending.
 */
export function buildHistory(activities: Activity[]): HistoryChain[] {
	const byId = new Map<string, Activity>();
	for (const a of activities) byId.set(a.id, a);

	const superseded = new Set<string>();
	for (const a of activities) {
		const parent = amendsId(a);
		if (parent) superseded.add(parent);
	}

	const heads = activities.filter((a) => !superseded.has(a.id));

	const chains: HistoryChain[] = heads.map((head) => {
		const priorVersions: Activity[] = [];
		const seen = new Set<string>([head.id]);
		let cursor: string | null = amendsId(head);
		while (cursor && byId.has(cursor) && !seen.has(cursor)) {
			seen.add(cursor);
			const prior = byId.get(cursor)!;
			priorVersions.push(prior);
			cursor = amendsId(prior);
		}
		priorVersions.sort((x, y) => y.created_at.localeCompare(x.created_at));
		return { head, priorVersions };
	});

	chains.sort((a, b) => {
		const d = rowDate(b.head).slice(0, 10).localeCompare(rowDate(a.head).slice(0, 10));
		return d !== 0 ? d : b.head.created_at.localeCompare(a.head.created_at);
	});
	return chains;
}
