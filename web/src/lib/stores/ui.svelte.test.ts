// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import { expect, test, beforeEach } from 'vitest';
import { ui } from './ui.svelte';

beforeEach(() => {
	ui.selectClient(null);
	ui.notesRevision = 0;
	ui.clientsRevision = 0;
	ui.sourceRevision = 0;
});

test('bumpNotesRevision increments the revision counter', () => {
	expect(ui.notesRevision).toBe(0);
	ui.bumpNotesRevision();
	ui.bumpNotesRevision();
	expect(ui.notesRevision).toBe(2);
});

test('bumpClientsRevision increments the revision counter', () => {
	expect(ui.clientsRevision).toBe(0);
	ui.bumpClientsRevision();
	ui.bumpClientsRevision();
	expect(ui.clientsRevision).toBe(2);
});

test('selectActivity opens an activity; selectClient clears it', () => {
	ui.selectActivity('a1');
	expect(ui.selectedActivityId).toBe('a1');
	ui.selectClient('c1');
	expect(ui.selectedActivityId).toBe(null);
});

test('openClientMindmap shows the client map; selecting an activity or a client clears it', () => {
	ui.selectClient('c1');
	ui.openClientMindmap();
	expect(ui.showClientMindmap).toBe(true);
	ui.selectActivity('a1');
	expect(ui.showClientMindmap).toBe(false);   // opening a note leaves the map
	ui.openClientMindmap();
	ui.selectClient('c2');
	expect(ui.showClientMindmap).toBe(false);   // switching client leaves the map
});

test('bumpSourceRevision increments the revision counter', () => {
	expect(ui.sourceRevision).toBe(0);
	ui.bumpSourceRevision();
	ui.bumpSourceRevision();
	expect(ui.sourceRevision).toBe(2);
});

test('sourceRevision and notesRevision are independent signals', () => {
	// A source delete changes no note's existence, status or ordering, so HistoryList must
	// have nothing to re-read. Folding the two counters together would blur that.
	ui.bumpSourceRevision();
	expect(ui.sourceRevision).toBe(1);
	expect(ui.notesRevision).toBe(0);
	ui.bumpNotesRevision();
	expect(ui.sourceRevision).toBe(1);
	expect(ui.notesRevision).toBe(1);
});
