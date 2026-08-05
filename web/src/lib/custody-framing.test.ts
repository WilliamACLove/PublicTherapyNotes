// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { describe, expect, test } from 'vitest';

/**
 * The custody-framing ban, enforced structurally.
 *
 * The doctrine (2026-07-27, `aae0139`): the product describes where material lives by
 * CUSTODY ("equipment you control"), never by LOCATION ("on your device"). On a LAN or
 * appliance deployment the note, the model and the provider keys live on the server, not on
 * the machine running the browser — so location framing is simply false there, and it is
 * false on exactly the deployment this product is built toward.
 *
 * WHY THIS FILE EXISTS. That sweep enumerated seven components and added a
 * `not.toMatch(/on your (device|computer)/i)` to each. The assertions were case-insensitive
 * and correct — but a per-component ban only covers components someone thought to list, and
 * `ModelPicker` was never listed. It went on rendering "On your device" as the label for the
 * local provider for four days after the sweep, on a per-note trust surface, defended by its
 * own test which positively asserted the phrase. Four other user-facing sites survived the
 * same way. A component written tomorrow cannot opt out of this one.
 *
 * Comments are scanned too, deliberately. `aae0139`'s own commit message diagnosed the cause
 * of the survival as the codebase already being inconsistent about this vocabulary; the
 * cheapest way to keep it uniform is not to carry the banned spelling anywhere. It also keeps
 * this gate a plain search with no comment-stripping heuristic — a gate whose own correctness
 * is obvious is a gate people trust, and the review lessons record what one that cries wolf
 * costs.
 *
 * Sources are read with Vite's `import.meta.glob(..., '?raw')` rather than `node:fs`, so the
 * gate needs no `@types/node` and runs identically under the `server` and `client` vitest
 * projects. Sibling gate on the api side: `services/api/tests/test_custody_framing.py`.
 */

/** Location framing. Narrow by design: these match the CLAIM forms, not every incidental use
 *  of the word "computer" — so PrivacyDataFlow's "your own equipment — your computer, or one
 *  your practice controls", which is correct precisely because it names both cases, never
 *  trips this and needs no allowance. */
const BANNED: { pattern: RegExp; why: string }[] = [
	{ pattern: /on (your|this) (device|computer)/i, why: 'location framing — use "equipment you control"' },
	{ pattern: /on-device/i, why: 'location framing — name the component ("the privacy firewall") or say "local"' },
	{ pattern: /(never leaves|stays on) your (device|computer)/i, why: 'location framing — say what stays in your custody' },
	/**
	 * Vague-destination framing (2026-08-01, maintainer). "An outside company" describes the
	 * destination as an unnamed party, and that is imprecise in the ALARMING direction: material
	 * goes to the AI provider the therapist chose, not to someone unknown. His words: "if it goes
	 * outside of the specific machine or their equipment it goes to their chosen AI provider — not
	 * 'an outside company' which could be anyone."
	 *
	 * The two correct forms, both in the tree now:
	 *  - material actually leaving  -> "the AI provider you chose" (or the real provider name,
	 *    interpolated from provenance — TrustReceipt does this; NEVER a hardcoded vendor)
	 *  - a negative claim           -> "nothing goes to anyone else" (broader AND more reassuring
	 *    than naming a category of recipient)
	 */
	{
		pattern: /outside compan(y|ies)/i,
		why: 'vague-destination framing — say "the AI provider you chose", or for a negative claim "anyone else"'
	}
];

/**
 * Every legitimate hit, enumerated and justified individually. An allowance asserts the
 * phrase is TRUE at that site; waving through a category rather than a line is how a false
 * claim rides in behind a true one.
 *
 * `snippet` is matched against the trimmed source line, so it survives reformatting and line
 * moves but not a rewrite of the sentence — which is the point: change the sentence and you
 * must re-justify the allowance.
 */
const ALLOWED: { file: string; snippet: string; why: string }[] = [
	{
		file: 'src/routes/settings/+page.svelte',
		snippet: 'and Simple mode are saved on this device; provider keys and session-material settings are',
		why:
			'TRUE, and load-bearing. This is the browser-localStorage half of a real contrast: format, ' +
			'model and Simple mode genuinely live in THIS browser, while provider keys and ' +
			'session-material settings are saved server-side to her account. "On this device" is the ' +
			'accurate word for the first half, and blurring it would hide a distinction she needs in ' +
			'order to predict what follows her to another browser.'
	}
];

/** Raw source of every non-test file under `src/`, keyed by repo-relative path.
 *  Test files are excluded: a ban assertion has to be able to NAME the phrase it bans, and a
 *  fixture proving a component renders custody framing may quote the wrong framing to prove
 *  its absence. */
const SOURCES: Record<string, string> = Object.fromEntries(
	Object.entries(
		import.meta.glob('/src/**/*.{svelte,ts,js}', { query: '?raw', import: 'default', eager: true })
	)
		.map(([path, text]) => [path.replace(/^\//, ''), text as string] as const)
		.filter(([path]) => !/\.(test|spec)\.[jt]s$/.test(path))
);

type Hit = { file: string; line: number; text: string; why: string };

function scan(): Hit[] {
	const hits: Hit[] = [];
	for (const [file, text] of Object.entries(SOURCES)) {
		text.split('\n').forEach((raw, i) => {
			for (const { pattern, why } of BANNED) {
				if (pattern.test(raw)) hits.push({ file, line: i + 1, text: raw.trim(), why });
			}
		});
	}
	return hits;
}

function isAllowed(hit: Hit): boolean {
	return ALLOWED.some((a) => hit.file === a.file && hit.text.includes(a.snippet));
}

describe('custody framing, never location framing', () => {
	test('no source file makes a location claim about where material lives', () => {
		const offenders = scan()
			.filter((h) => !isAllowed(h))
			.map((h) => `${h.file}:${h.line}\n    ${h.text}\n    → ${h.why}`);
		expect(offenders).toEqual([]);
	});

	// Without this, an allowance whose sentence was rewritten or deleted would sit here
	// forever, quietly widening the hole for the next line that happens to match its snippet.
	test('every allowance still describes a line that exists', () => {
		const hits = scan();
		const stale = ALLOWED.filter(
			(a) => !hits.some((h) => h.file === a.file && h.text.includes(a.snippet))
		).map((a) => `${a.file} — no line matches: "${a.snippet}"`);
		expect(stale).toEqual([]);
	});

	// Proves the scan can see the files it claims to cover: an empty or mis-rooted glob would
	// make the ban above pass vacuously.
	test('the scan covers the real source tree', () => {
		const files = Object.keys(SOURCES);
		expect(files.length).toBeGreaterThan(50);
		expect(files).toContain('src/lib/components/ModelPicker.svelte');
		expect(files).toContain('src/routes/settings/+page.svelte');
		expect(files.some((f) => /\.(test|spec)\.ts$/.test(f))).toBe(false);
	});
});
