// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * App-shell UI state (Svelte 5 runes). This is the single source of truth
 * for "what's selected" — later tasks (capture form, note view, profile
 * editor) key their working state off `selectedClientId` /
 * `selectedActivityId` rather than tracking their own copies, so that
 * switching clients or activities is guaranteed to be observed everywhere.
 *
 * Per FR-CM-4 (activity isolation): selecting a different client must fully
 * clear any in-progress activity — `selectClient` enforces that here, at the
 * root, rather than leaving each consumer to remember to clear itself.
 */
class UiStore {
	selectedClientId: string | null = $state(null);
	/**
	 * The activity currently open in the center pane *from history* (null = compose mode).
	 * Read by Shell to swap the center pane between CaptureForm and OpenActivity, and by
	 * HistoryList to highlight the open row.
	 */
	selectedActivityId: string | null = $state(null);
	/** When true (and a client is selected), the center pane shows that client's aggregate mindmap
	 * instead of the compose/open-note surface. Cleared by selecting an activity or switching client. */
	showClientMindmap: boolean = $state(false);
	simpleMode: boolean = $state(false);

	/**
	 * Bumped whenever the set of activities changes (a note created, signed, or amended),
	 * so HistoryList can re-fetch without the writer needing to know about it.
	 */
	notesRevision: number = $state(0);

	/**
	 * Bumped whenever the set of clients ClientList shows must change (a client archived or
	 * brought back), so ClientList can re-fetch without the writer needing to know about it.
	 * Without this, an archive confirmed in ProfileEditor would leave the just-archived client
	 * sitting in ClientList's default view for the rest of the session — contradicting the
	 * archive dialog's own claim that archiving hides the client from the list.
	 */
	clientsRevision: number = $state(0);

	/**
	 * Bumped whenever SOURCE MATERIAL changes — a sign purge, a per-note delete, a bulk delete,
	 * a recording discard, a draft delete. Read by every surface that displays retained material
	 * or its absence: SourcePanel, ProfileEditor's roll-up, and the mindmaps' node-absence copy.
	 *
	 * Deliberately NOT folded into `notesRevision`: a source delete changes no note's existence,
	 * status or ordering, so HistoryList has nothing to re-read, and one counter meaning two
	 * things is a counter neither consumer can reason about. Part-C 2026-07-30 found the cost of
	 * having no such signal — the panel kept claiming material was kept that signing had just
	 * destroyed, and the roll-up offered a bulk delete for material that no longer existed.
	 *
	 * ── THE CONTRACT EVERY CONSUMER OWES ────────────────────────────────────────────────────
	 * If your effect re-reads from the server when this changes, it MUST discard a response that
	 * is no longer the newest. Not optional, and not theoretical: `ProfileEditor` shipped with no
	 * guard at all, and two bulk deletes at click speed restored pre-delete counts and re-offered
	 * "Delete all" for material that no longer existed — a destroyed-material affordance rebuilt
	 * from a stale read.
	 *
	 * Use ONE of these two, and copy the nearest existing example rather than inventing a third:
	 *
	 *   1. Monotonic fetch id — the default, and the one to copy when the fetch is per-activity.
	 *      `SourcePanel.svelte` (`fetchSeq` + `loadedFor`) and `ModelAudit.svelte` are the
	 *      references. Increment on entry, compare on return, drop if superseded. This is also
	 *      the only shape that survives an invalidation arriving MID-flight.
	 *   2. Per-run `cancelled` flag — acceptable when the effect owns its whole lifecycle and
	 *      re-runs wholesale. `ClientMindmap.svelte` / `SessionPrep.svelte` are the references.
	 *
	 * A consumer that does NOT fetch (it only clears local state, as `CaptureForm.svelte` does)
	 * needs no guard — there is no response that can arrive late. Say so in a comment, so the
	 * next reader can tell "no guard needed" from "guard forgotten".
	 *
	 * This paragraph exists because the alternative is what actually happened: by 2026-08-03 nine
	 * components consumed this counter through five hand-rolled patterns, two of them added in a
	 * single day. Four-patterns-for-one-contract is what let the `ProfileEditor` gap through, and
	 * the count is going up, not down. Read this before adding the tenth.
	 * ────────────────────────────────────────────────────────────────────────────────────────
	 */
	sourceRevision: number = $state(0);
	/**
	 * The activity a `sourceRevision` bump concerns, or `null` when the bump doesn't name one
	 * (client-wide bulk delete, or a caller that predates this field). `sourceRevision` alone
	 * is a pure "something changed, re-read" signal by design — every surface that displays
	 * retained material re-reads on ANY bump, which is correct for them. But `CaptureForm`'s
	 * preserved capture text must NOT be wiped by every bump, only by one that concerns the
	 * activity it is holding (a delete of ITS OWN drafted note's source) — otherwise signing a
	 * note, discarding an unrelated recording, or a bulk delete on a different activity clears
	 * text that exists nowhere but this browser. See `bumpSourceRevision`.
	 */
	sourceRevisionActivityId: string | null = $state(null);

	/** Select a client (or clear the selection with `null`); always drops any selected activity. */
	selectClient(id: string | null): void {
		this.selectedClientId = id;
		this.selectedActivityId = null;
		this.showClientMindmap = false;
	}

	/** Select an activity (or clear the selection with `null`). */
	selectActivity(id: string | null): void {
		this.selectedActivityId = id;
		this.showClientMindmap = false;
	}

	/** Open the selected client's aggregate mindmap in the center pane. */
	openClientMindmap(): void {
		this.showClientMindmap = true;
	}

	setSimpleMode(value: boolean): void {
		this.simpleMode = value;
	}

	toggleSimpleMode(): void {
		this.simpleMode = !this.simpleMode;
	}

	/** Signal that the activity list changed (create/sign/amend) — HistoryList re-fetches. */
	bumpNotesRevision(): void {
		this.notesRevision += 1;
	}

	/** Signal that the client set changed in a way ClientList must reflect (archived/unarchived)
	 * — ClientList re-fetches. */
	bumpClientsRevision(): void {
		this.clientsRevision += 1;
	}

	/** Signal that source material changed (purged at sign, deleted, discarded) — every surface
	 *  that shows retained material or its absence re-reads. `activityId`, when the caller has
	 *  one, names which activity the change concerns (see `sourceRevisionActivityId`); callers
	 *  that don't pass one (a client-wide bulk delete) leave it `null`. */
	bumpSourceRevision(activityId: string | null = null): void {
		this.sourceRevisionActivityId = activityId;
		this.sourceRevision += 1;
	}
}

export const ui = new UiStore();
