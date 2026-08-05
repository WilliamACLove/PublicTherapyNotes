// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * Unauthenticated-navigation gate for the multi-user LAN deployment
 * (sub-project A). Runs on both SSR and the client: SvelteKit's `fetch`
 * forwards the request's cookies during SSR, and the browser sends them on
 * client-side navigations; either way the proxy (`hooks.server.ts`) relays
 * `Cookie` to the api. `/login` short-circuits so an unauthenticated user
 * can actually reach the sign-in form instead of being redirected in a loop.
 *
 * The **About & Privacy** docs (`/about`) are also public: a prospective user
 * (or a therapist's IT reviewer) can read how their data is protected before
 * signing in — this is part of the trust pitch. `/about` carries no PHI and no
 * authed data: the visualizations are static, and its one API call
 * (`GET /v1/status`) stays auth-gated, so pre-login it fails safe to the
 * no-encryption-claim wording (never a false green). PUBLIC_PATHS is an exact
 * allow-list — every other route still requires a valid session (proven by
 * `layout.test.ts`).
 */
import { redirect } from '@sveltejs/kit';
import type { LayoutLoad } from './$types';

const PUBLIC_PATHS = new Set(['/login', '/about']);

export const load: LayoutLoad = async ({ fetch, url }) => {
	if (PUBLIC_PATHS.has(url.pathname)) return {};
	const r = await fetch('/api/auth/me');
	if (!r.ok) throw redirect(303, '/login');
	return { user: await r.json() };
};
