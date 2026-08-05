// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.
import { defineConfig } from '@playwright/test';

// Runs against the live compose stack (see Task 9 CI); no webServer here
// since the api's /v1/generate must be reachable through the dev/prod proxy.
export default defineConfig({
	testDir: 'tests',
	use: { baseURL: process.env.WEB_BASE_URL ?? 'http://localhost:5173' },
	reporter: 'list'
});
