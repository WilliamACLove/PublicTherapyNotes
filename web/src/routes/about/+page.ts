// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

// /about is a client-interactive docs viewer whose deep-link target lives in the
// URL hash (never sent to the server). Rendering client-only removes the
// cold-load flash where SSR paints the first doc before the client resolves the
// hash. The public-path auth allow-list in +layout.ts still applies.
export const ssr = false;
