<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Mindmap Slice 1 — a collapsed-by-default, opt-in list of insight nodes the local model
	 * pulled out of the completed note (`app/generation/mindmap.py`). Every node the
	 * API returns is already grounded on a VERBATIM quote from the note (ungrounded
	 * candidates never make it out of the pipeline), so the quote is rendered as the asserted
	 * fact ("from this session's note"); the label + category are the model's INTERPRETATION of that
	 * quote and are always marked "AI-suggested" — on a `data-*` attribute, never color alone —
	 * until the clinician gives the node their own label. Available on draft or signed sessions
	 * alike (a reflection aid, not a note fact) — never sign-gated. `dismissed` nodes are never
	 * rendered; curation (confirm/edit label/change category/dismiss) always round-trips through
	 * the API before the row reflects it, so what's on screen is always what's persisted.
	 */
	import { untrack } from 'svelte';
	import { ChevronDown, ChevronRight, Sparkles, Check, X, Pencil, Trash2 } from '@lucide/svelte';
	import {
		getMindmap,
		generateMindmap,
		patchMindmapNode,
		getConnections,
		suggestConnections,
		patchConnection,
		saveNodePosition,
		resetLayout,
		frameworkCategories,
		deleteMindmapNode,
		addManualNode,
		addManualConnection,
		DEFAULT_FRAMEWORK,
		type MindmapNode,
		type MindmapConnection
	} from '$lib/api/mindmap';
	import MindmapGraph from './MindmapGraph.svelte';
	import ModelPicker from './ModelPicker.svelte';
	import ModelAudit from './ModelAudit.svelte';
	import MindmapEgressReceipt from './MindmapEgressReceipt.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import { readProvenanceValue, type Provenance } from '$lib/api/activities';
	import { absenceCopy } from '$lib/mindmap/absence';
	import { onMount } from 'svelte';
	import { ui } from '$lib/stores/ui.svelte';

	let {
		activityId,
		clientId,
		clientFramework = DEFAULT_FRAMEWORK,
		cloudDisabled = false
	}: {
		activityId: string;
		clientId?: string | null;
		clientFramework?: string;
		/** NFR-SEC-1: true on a transcript-derived / recording-bearing note — the picker's
		 * cloud options are disabled ("unavailable for recorded sessions") and generation
		 * never sends a cloud model. The server refuses cloud regardless; this keeps the
		 * picker honest instead of offering a doomed choice. */
		cloudDisabled?: boolean;
	} = $props();

	let open = $state(false);
	let nodes = $state<MindmapNode[] | null>(null);
	let loading = $state(false);
	let loadError = $state(false);
	let generating = $state(false);
	let genError = $state(false);
	let editingId = $state<string | null>(null);
	let editValue = $state('');
	let model = $state('');
	let provenance = $state<Provenance | null>(null);
	// Set once a generation has completed THIS session (never on the initial getMindmap load of
	// pre-existing nodes — provenance is per-generation, so opening a panel with old nodes
	// correctly shows no receipt). Gates the receipt instead of a truthy `provenance` so an
	// unconfirmed/malformed-provenance generation still shows the honest pending line rather
	// than rendering nothing.
	let generated = $state(false);

	onMount(() => {
		if (!settings.modelsLoaded) void settings.refreshModels();
	});
	// Default to Local: seed the first available local model id once the catalog is present.
	$effect(() => {
		if (!model) {
			const local = settings.modelGroupsForDisplay.find((g) => g.provider === 'local' && g.available);
			if (local?.models[0]) model = local.models[0].id;
		}
	});
	function selectedIsCloud(): boolean {
		return settings.modelGroupsForDisplay.some(
			(g) => g.provider !== 'local' && g.provider !== 'current' && g.models.some((m) => m.id === model)
		);
	}

	let connections = $state<MindmapConnection[] | null>(null);
	let suggesting = $state(false);
	let suggestError = $state(false);
	let connLoadError = $state(false);

	let view = $state<'graph' | 'list'>('graph');

	// Slice 5d: delete is permanent (hard-delete, cascades quotes+connections) — gated behind its
	// own confirm step, mirroring the destructive-confirm pattern used for Delete draft elsewhere
	// (see NoteView.svelte's `deleteStatus`). Keyed by node id since several rows can be in view.
	let deleteConfirmId = $state<string | null>(null);
	let deleteError = $state(false);
	async function onDeleteNode(id: string) {
		deleteError = false;
		try {
			await deleteMindmapNode(id);
			nodes = (nodes ?? []).filter((n) => n.id !== id);
			// the API cascades the node's connections server-side; drop them from the client's
			// held list too so nothing here ever points at a node that no longer exists.
			connections = (connections ?? []).filter((c) => c.from_node_id !== id && c.to_node_id !== id);
		} catch {
			deleteError = true;
		} finally {
			deleteConfirmId = null;
		}
	}

	// Slice 5d: "+ Add node" — a clinician-authored insight, no quote, highest-trust tier. Requires
	// clientId (the parent thread's client); the button is disabled without one.
	let addingNode = $state(false);
	let newNodeLabel = $state('');
	let newNodeCategory = $state('');
	let addNodeError = $state(false);
	function openAddNode() {
		addingNode = true;
		newNodeLabel = '';
		newNodeCategory = frameworkCategories(clientFramework)[0] ?? '';
		addNodeError = false;
	}
	async function saveNewNode() {
		if (!clientId) return;
		const label = newNodeLabel.trim();
		if (!label) return;
		addNodeError = false;
		try {
			const created = await addManualNode(clientId, { category: newNodeCategory, label });
			nodes = [...(nodes ?? []), created];
			addingNode = false;
		} catch {
			addNodeError = true;
		}
	}

	// Slice 5d: "+ Add connection" — pick two of the current live nodes; no self-loop.
	let addingConnection = $state(false);
	let newConnFrom = $state('');
	let newConnTo = $state('');
	let addConnError = $state(false);
	function openAddConnection() {
		addingConnection = true;
		newConnFrom = visibleNodes[0]?.id ?? '';
		newConnTo = visibleNodes[1]?.id ?? '';
		addConnError = false;
	}
	async function saveNewConnection() {
		if (!clientId || !newConnFrom || !newConnTo || newConnFrom === newConnTo) return;
		addConnError = false;
		try {
			const created = await addManualConnection(clientId, {
				from_node_id: newConnFrom,
				to_node_id: newConnTo
			});
			connections = [...(connections ?? []), created];
			addingConnection = false;
		} catch {
			addConnError = true;
		}
	}

	/** Persist a dragged node's position; reflect the returned node locally. */
	async function onSavePosition(id: string, x: number, y: number) {
		const updated = await saveNodePosition(id, x, y);
		nodes = (nodes ?? []).map((n) => (n.id === id ? updated : n));
	}
	async function onResetLayout() {
		nodes = await resetLayout(activityId);
	}

	/** Live (non-dismissed) nodes — the set connections may be drawn between. */
	let liveNodeCount = $derived((nodes ?? []).filter((n) => n.state !== 'dismissed').length);
	let suggestedConnections = $derived((connections ?? []).filter((c) => c.state === 'suggested'));
	let establishedConnections = $derived((connections ?? []).filter((c) => c.state === 'confirmed'));

	/** The only client-side filter this component is allowed to apply — everything else about
	 * a node (its label, category, grounding) is shown exactly as the API returned it. */
	let visibleNodes = $derived((nodes ?? []).filter((n) => n.state !== 'dismissed'));

	/** Slice 5e: the session date for the Copy-text header, read off a node this session already
	 * loaded (`_out` stamps every node from THIS activity with its own session_date) — no new
	 * fetch. Absent/empty just degrades the exported header (see `export.ts`). */
	let mapDate = $derived(visibleNodes.find((n) => n.session_date)?.session_date ?? '');

	/** Same invalidation contract as SourcePanel: a purge changes what `source_absence` should
	 *  say on every card, and the mindmap is lazy-on-expand, so closed means DROP, not re-read. */
	let loadedFor = $state<string | null>(null);
	const token = $derived(`${activityId}:${ui.sourceRevision}`);

	/** Which activity the per-generation state below (`generated`, `provenance`, the transient
	 *  errors, an armed delete) belongs to. Tracked SEPARATELY from `loadedFor`, which folds
	 *  `ui.sourceRevision` in: a revision bump re-reads the same version's nodes and must leave
	 *  the generation state alone, while a VERSION change must clear it.
	 *
	 *  Why it matters: `list_mindmap` is activity-scoped, so a fresh amendment starts with zero
	 *  nodes. NoteView swaps its `id` in place on amend and (in the compose pane) never remounts
	 *  this component, so without this reset the new version's empty node list collides with the
	 *  previous version's `generated = true` and the panel reads "No insights could be drawn from
	 *  this note." — asserting a model ran on a version where none did — while the egress receipt
	 *  goes on describing a send that happened on the version before. */
	let loadedActivity: string | null = null;

	$effect(() => {
		void activityId;
		void ui.sourceRevision;
		untrack(() => {
			if (loadedActivity !== activityId) {
				loadedActivity = activityId;
				generated = false;
				provenance = null;
				genError = false;
				suggestError = false;
				deleteConfirmId = null;
			}
			if (loadedFor === token) return;
			// Any read still in flight is now superseded: its `finally` is gated on
			// `mine === token` and will no longer fire, so nothing else will ever clear this.
			// Left stranded, `toggle()`'s `!loading` refuses to re-read and the panel renders
			// "Loading…" indefinitely — an interface asserting an ongoing action that is not
			// happening. Mirrors `SourcePanel.svelte`'s invalidation block. Unconditional here:
			// when `open`, `reload()` re-sets it on the next line if it needs the skeleton.
			loading = false;
			if (open) {
				void reload();
			} else {
				nodes = null;
				connections = null;
			}
		});
	});

	async function reload() {
		// Review fix (Finding 4): a superseded response (an older `reload()` call resolving
		// after a newer one, e.g. two source-destroying events landing in quick succession while
		// this panel is open) must never overwrite fresher nodes or stamp `loadedFor` with the
		// newer token — that would silently pin a stale absence state until the next token change.
		// Same guard shape as SourcePanel's `fetchSeq`/`mine` check.
		const mine = token;
		// Review fix (Finding 2): only the FIRST load (nodes still null) shows the skeleton — a
		// token-driven re-read of already-rendered content must keep it mounted, mirroring the
		// eager components' `isRefresh` gate. A failed refresh still surfaces via `loadError`.
		if (nodes === null) loading = true;
		loadError = false;
		try {
			const result = await getMindmap(activityId);
			if (mine !== token) return; // superseded — a newer read owns the panel now
			nodes = result;
			loadedFor = mine;
		} catch {
			// The guard covers the FAILURE writes too: a superseded call's rejection landing after
			// a newer call succeeded would otherwise replace a correctly-loaded map with "Couldn't
			// load the mindmap." — an error about a read nobody is waiting on any more.
			if (mine !== token) return;
			loadError = true;
		} finally {
			if (mine === token) loading = false;
		}
		// Connections are secondary to the node list — their own failure must never hide an
		// otherwise-successfully-loaded set of nodes behind the generic mindmap load error.
		if (!loadError) {
			connLoadError = false;
			try {
				const result = await getConnections(activityId);
				if (mine !== token) return;
				connections = result;
			} catch {
				if (mine !== token) return;
				connLoadError = true;
			}
		}
	}

	async function toggle() {
		open = !open;
		if (open && loadedFor !== token && !loading) await reload();
	}

	async function onGenerate() {
		// Same `mine === token` guard as `reload()` above, and for a sharper reason: a generation
		// still in flight when `activityId` changes (she amends the note while the map builds) used
		// to write the OLD version's nodes, provenance and `generated` onto the NEW one — a cloud
		// egress receipt on a version from which nothing was sent. Every write below is guarded,
		// including the failure and the `generating` flag, so a superseded run can neither claim
		// the new version's map nor strand its spinner.
		const mine = token;
		generating = true;
		genError = false;
		try {
			// cloudDisabled: belt to the picker's braces — never send a cloud model off a
			// recorded note even if the selection somehow slipped through.
			const res = await generateMindmap(
				activityId,
				!cloudDisabled && selectedIsCloud() ? model : undefined
			);
			if (mine !== token) return; // superseded — a different note owns this panel now
			nodes = res.nodes;
			provenance = readProvenanceValue(res.provenance);
			generated = true;
		} catch {
			if (mine !== token) return;
			genError = true;
		} finally {
			if (mine === token) generating = false;
		}
	}

	/** Every curation action goes through the API first; the row only ever reflects what came
	 * back, never an optimistic guess. */
	async function updateNode(id: string, patch: Parameters<typeof patchMindmapNode>[1]) {
		const updated = await patchMindmapNode(id, patch);
		nodes = (nodes ?? []).map((n) => (n.id === id ? updated : n));
	}

	function startEdit(n: MindmapNode) {
		editingId = n.id;
		editValue = n.clinician_label ?? n.ai_label;
	}

	async function saveEdit(id: string) {
		const value = editValue.trim();
		if (!value) return;
		await updateNode(id, { clinician_label: value });
		editingId = null;
	}

	async function onSuggestConnections() {
		// Same guard, same reason as `onGenerate`: a suggestion run resolving after an amend would
		// otherwise hang the previous version's proposed connections on the new one.
		const mine = token;
		suggesting = true;
		suggestError = false;
		try {
			const result = await suggestConnections(activityId);
			if (mine !== token) return;
			connections = result;
		} catch {
			if (mine !== token) return;
			suggestError = true;
		} finally {
			if (mine === token) suggesting = false;
		}
	}

	/** Curation round-trips through the API; the list only reflects what came back. Confirmed
	 * moves to Established; rejected disappears (server no longer returns it). */
	async function curateConnection(id: string, state: 'confirmed' | 'rejected') {
		const updated = await patchConnection(id, state);
		if (updated.state === 'rejected') {
			connections = (connections ?? []).filter((c) => c.id !== id);
		} else {
			connections = (connections ?? []).map((c) => (c.id === id ? updated : c));
		}
	}
</script>

<div class="mt-3 rounded-xl border border-hairline bg-panel" data-testid="mindmap">
	<button
		type="button"
		class="flex w-full items-center gap-1.5 px-4 py-2.5 text-left text-xs font-medium tracking-wide text-ink-muted uppercase"
		data-testid="mindmap-toggle"
		aria-expanded={open}
		aria-controls={`mindmap-panel-${activityId}`}
		onclick={toggle}
	>
		{#if open}<ChevronDown class="h-3.5 w-3.5" aria-hidden="true" />{:else}<ChevronRight
				class="h-3.5 w-3.5"
				aria-hidden="true"
			/>{/if}
		Mindmap
	</button>

	<!-- Width (2026-08-01): NoteView breaks this whole panel out to 56rem, but only the GRAPH earns
	     that width. Every other block here is prose or a compact receipt, so it stays at the reading
	     measure — `mx-auto max-w-[38rem]`, centred, which lands it on exactly the same left/right
	     edges as the 38rem column the breakout is centred on. That is what keeps the nested
	     `ModelAudit` below aligned with the identically-labelled one above it in NoteView.
	     INVARIANT: every direct child of this panel except `MindmapGraph` carries that measure —
	     `Mindmap.svelte.test.ts` asserts it structurally, so a new block cannot quietly go ragged. -->
	<div
		id={`mindmap-panel-${activityId}`}
		class={open ? 'border-t border-hairline px-4 py-3 text-sm' : ''}
	>
		{#if open}
			<div class="mx-auto mb-3 flex max-w-[38rem] flex-col gap-2">
				<p class="text-xs text-ink-faint">
					Insights drawn from your note — quotes are verbatim from the note you approved; labels
					are the model's reading of them.
				</p>
				<div class="flex flex-wrap items-center gap-2">
					<button
						type="button"
						class="shrink-0 rounded-md border border-sage/40 bg-sage-soft px-2.5 py-1.5 text-xs font-medium text-sage-dark hover:bg-sage-soft/70 disabled:opacity-50"
						data-testid="mindmap-suggest-connections"
						disabled={suggesting || liveNodeCount < 2}
						title={liveNodeCount < 2 ? 'Need at least two insights to connect' : ''}
						onclick={onSuggestConnections}
					>
						{suggesting ? 'Suggesting…' : 'Suggest connections'}
					</button>
					<button
						type="button"
						class="shrink-0 rounded-md border border-sage/40 bg-sage-soft px-2.5 py-1.5 text-xs font-medium text-sage-dark hover:bg-sage-soft/70 disabled:opacity-60"
						data-testid="mindmap-generate"
						disabled={generating}
						onclick={onGenerate}
					>
						{generating ? 'Mindmapping…' : 'Mindmap this session'}
					</button>
					<ModelPicker bind:value={model} disabled={generating} {cloudDisabled} />
				</div>
			</div>

			<div class="mx-auto mb-3 flex max-w-[38rem] flex-wrap items-center justify-between gap-2">
				<div class="inline-flex rounded-lg border border-hairline p-0.5 text-xs" role="tablist">
					<button type="button" role="tab" aria-selected={view === 'graph'}
						class={'rounded-md px-2.5 py-1 ' + (view === 'graph' ? 'bg-sage-soft font-medium text-sage-dark' : 'text-ink-muted')}
						data-testid="mindmap-view-graph" onclick={() => (view = 'graph')}>Graph</button>
					<button type="button" role="tab" aria-selected={view === 'list'}
						class={'rounded-md px-2.5 py-1 ' + (view === 'list' ? 'bg-sage-soft font-medium text-sage-dark' : 'text-ink-muted')}
						data-testid="mindmap-view-list" onclick={() => (view = 'list')}>List</button>
				</div>
				<div class="flex shrink-0 items-center gap-1.5">
					<button type="button"
						class="rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 disabled:opacity-50"
						data-testid="mindmap-add-node" disabled={!clientId}
						title={!clientId ? 'No client on this note yet' : ''}
						onclick={openAddNode}>+ Add node</button>
					<button type="button"
						class="rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 disabled:opacity-50"
						data-testid="mindmap-add-connection" disabled={!clientId || liveNodeCount < 2}
						title={!clientId ? 'No client on this note yet' : liveNodeCount < 2 ? 'Need at least two insights to connect' : ''}
						onclick={openAddConnection}>+ Add connection</button>
				</div>
			</div>

			{#if addingNode}
				<div class="mx-auto mb-3 flex max-w-[38rem] flex-wrap items-center gap-2 rounded-lg border border-hairline bg-paper px-3 py-2.5">
					<input type="text"
						class="min-w-[10rem] flex-1 rounded border border-hairline bg-paper px-1.5 py-1 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
						data-testid="manual-node-label" placeholder="In your own words…"
						bind:value={newNodeLabel} />
					<select
						class="rounded border border-hairline bg-paper px-1.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-sage"
						data-testid="manual-node-category" value={newNodeCategory}
						onchange={(e) => (newNodeCategory = e.currentTarget.value)}>
						{#each frameworkCategories(clientFramework) as c (c)}<option value={c}>{c}</option>{/each}
					</select>
					<button type="button"
						class="rounded-md border border-sage/40 bg-sage-soft px-2.5 py-1.5 text-xs font-medium text-sage-dark hover:bg-sage-soft/70 disabled:opacity-50"
						data-testid="manual-node-save" disabled={!newNodeLabel.trim()} onclick={saveNewNode}>Save</button>
					<button type="button" class="text-xs text-ink-faint hover:text-ink-muted"
						onclick={() => (addingNode = false)}>Cancel</button>
					{#if addNodeError}
						<p class="w-full text-xs text-terracotta" data-testid="mindmap-add-node-error">
							Couldn't add this node — try again.
						</p>
					{/if}
				</div>
			{/if}

			{#if addingConnection}
				<div class="mx-auto mb-3 flex max-w-[38rem] flex-wrap items-center gap-2 rounded-lg border border-hairline bg-paper px-3 py-2.5">
					<select
						class="rounded border border-hairline bg-paper px-1.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-sage"
						data-testid="mindmap-connection-from" value={newConnFrom}
						onchange={(e) => (newConnFrom = e.currentTarget.value)}>
						{#each visibleNodes as n (n.id)}<option value={n.id}>{n.clinician_label ?? n.ai_label}</option>{/each}
					</select>
					<span class="text-ink-faint">⟷</span>
					<select
						class="rounded border border-hairline bg-paper px-1.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-sage"
						data-testid="mindmap-connection-to" value={newConnTo}
						onchange={(e) => (newConnTo = e.currentTarget.value)}>
						{#each visibleNodes as n (n.id)}<option value={n.id}>{n.clinician_label ?? n.ai_label}</option>{/each}
					</select>
					<button type="button"
						class="rounded-md border border-sage/40 bg-sage-soft px-2.5 py-1.5 text-xs font-medium text-sage-dark hover:bg-sage-soft/70 disabled:opacity-50"
						data-testid="mindmap-connection-save"
						disabled={!newConnFrom || !newConnTo || newConnFrom === newConnTo}
						onclick={saveNewConnection}>Save</button>
					<button type="button" class="text-xs text-ink-faint hover:text-ink-muted"
						onclick={() => (addingConnection = false)}>Cancel</button>
					{#if addConnError}
						<p class="w-full text-xs text-terracotta" data-testid="mindmap-add-connection-error">
							Couldn't add this connection — try again.
						</p>
					{/if}
				</div>
			{/if}

			{#if deleteError}
				<p class="mx-auto mb-2 max-w-[38rem] text-xs text-terracotta" data-testid="mindmap-delete-error">
					Couldn't delete that node — try again.
				</p>
			{/if}

			{#if genError}
				<p class="mx-auto mb-2 max-w-[38rem] text-xs text-terracotta" data-testid="mindmap-generate-error">
					Couldn't mindmap this session — try again.
				</p>
			{/if}

			{#if suggestError}
				<p class="mx-auto mb-2 max-w-[38rem] text-xs text-terracotta" data-testid="mindmap-suggest-error">
					Couldn't suggest connections — try again.
				</p>
			{/if}

			{#if connLoadError}
				<p class="mx-auto mb-2 max-w-[38rem] text-xs text-terracotta" data-testid="mindmap-connections-load-error">
					Couldn't load connections — reopen to retry.
				</p>
			{/if}

			{#if loading}
				<p class="mx-auto max-w-[38rem] text-ink-faint" data-testid="mindmap-loading">Loading…</p>
			{:else if loadError}
				<p class="mx-auto max-w-[38rem] text-terracotta" data-testid="mindmap-error">Couldn't load the mindmap.</p>
			{:else if view === 'graph'}
				{#if visibleNodes.length === 0}
					<p class="mx-auto max-w-[38rem] text-ink-faint" data-testid="mindmap-empty">
						{#if generated}
							No insights could be drawn from this note.
						{:else}
							No insights yet — Mindmap this session.
						{/if}
					</p>
				{:else}
					<MindmapGraph
						nodes={nodes ?? []}
						connections={connections ?? []}
						onPatchNode={(id, patch) => updateNode(id, patch as Parameters<typeof updateNode>[1])}
						onPatchConnection={curateConnection}
						{onSavePosition}
						{onResetLayout}
						{onDeleteNode}
						title=""
						date={mapDate}
					/>
				{/if}
			{:else if visibleNodes.length === 0}
				<p class="mx-auto max-w-[38rem] text-ink-faint" data-testid="mindmap-empty">
					{#if generated}
						No insights could be drawn from this note.
					{:else}
						No insights yet — Mindmap this session.
					{/if}
				</p>
			{:else}
				<ul class="mx-auto flex max-w-[38rem] flex-col gap-2.5">
					{#each visibleNodes as n (n.id)}
						{@const displayLabel = n.clinician_label ?? n.ai_label}
						{@const aiSuggested = n.clinician_label == null}
						<li
							class="rounded-lg border border-hairline bg-paper px-3 py-2.5"
							data-testid="mindmap-node"
							data-node-state={n.state}
							data-origin={n.origin ?? 'ai'}
						>
							<div class="flex flex-wrap items-start justify-between gap-2">
								<div class="flex flex-1 flex-col gap-1">
									<div class="flex flex-wrap items-center gap-1.5">
										<select
											class="rounded px-1.5 py-0.5 text-[10px] font-medium tracking-wide uppercase bg-hairline/60 text-ink-muted focus:outline-none focus:ring-2 focus:ring-sage"
											data-testid="mindmap-category-select"
											value={n.category}
											onchange={(e) => updateNode(n.id, { category: e.currentTarget.value })}
										>
											{#each Array.from(new Set([...frameworkCategories(clientFramework), n.category])) as c (c)}
												<option value={c}>{c}</option>
											{/each}
										</select>
										{#if n.state === 'confirmed'}
											<span
												class="flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-sage-dark"
												>
												<Check class="h-2.5 w-2.5" aria-hidden="true" /> confirmed
											</span>
										{/if}
									</div>

									{#if editingId === n.id}
										<div class="flex items-center gap-1.5">
											<input
												type="text"
												class="flex-1 rounded border border-hairline bg-paper px-1.5 py-1 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
												data-testid="mindmap-label-input"
												bind:value={editValue}
											/>
											<button
												type="button"
												class="rounded p-1 text-sage hover:bg-sage-soft"
												data-testid="mindmap-label-save"
												onclick={() => saveEdit(n.id)}
											>
												<Check class="h-3.5 w-3.5" aria-hidden="true" />
											</button>
											<button
												type="button"
												class="rounded p-1 text-ink-faint hover:bg-hairline/60"
												data-testid="mindmap-label-cancel"
												onclick={() => (editingId = null)}
											>
												<X class="h-3.5 w-3.5" aria-hidden="true" />
											</button>
										</div>
									{:else}
										<p
											class="flex items-center gap-1.5 text-sm font-medium text-ink"
											data-testid="mindmap-ai-label"
											data-ai-suggested={aiSuggested}
										>
											{displayLabel}
											{#if n.origin === 'clinician'}
												<span
													class="flex items-center gap-0.5 rounded bg-sage-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-sage-dark uppercase"
													data-testid="node-your-note"
												>
													Your note
												</span>
											{:else if aiSuggested}
												<span
													class="flex items-center gap-0.5 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase"
												>
													<Sparkles class="h-2.5 w-2.5" aria-hidden="true" /> AI-suggested
												</span>
											{/if}
										</p>
									{/if}

									{#if n.origin === 'clinician'}
										<p class="text-xs text-ink-faint">Written by you</p>
									{:else if n.quote}
										<blockquote
											class="border-l-2 border-hairline pl-2 text-xs text-ink-muted italic"
											data-testid="mindmap-quote"
										>
											&ldquo;{n.quote}&rdquo;
											<span class="not-italic text-ink-faint">— from this session's note</span>
										</blockquote>
										{#if (n.session_count ?? 1) > 1}
											<span class="w-fit rounded bg-sage-soft px-1.5 py-0.5 text-[10px] font-medium text-sage-dark" data-testid="mindmap-node-weight">supported by {n.session_count} sessions</span>
										{/if}
									{:else}
										<p class="text-xs text-ink-faint" data-testid="mindmap-quote-absent">
											{absenceCopy(n.source_absence)}
										</p>
									{/if}
								</div>

								<div class="flex shrink-0 items-center gap-1">
									{#if n.state !== 'confirmed'}
										<button
											type="button"
											class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft"
											data-testid="mindmap-confirm"
											onclick={() => updateNode(n.id, { state: 'confirmed' })}
										>
											<Check class="h-3 w-3" aria-hidden="true" /> Confirm
										</button>
									{/if}
									{#if editingId !== n.id}
										<button
											type="button"
											class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40"
											data-testid="mindmap-edit-label-toggle"
											onclick={() => startEdit(n)}
										>
											<Pencil class="h-3 w-3" aria-hidden="true" /> Edit label
										</button>
									{/if}
									<button
										type="button"
										class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40"
										data-testid="mindmap-dismiss"
										onclick={() => updateNode(n.id, { state: 'dismissed' })}
									>
										<X class="h-3 w-3" aria-hidden="true" /> Dismiss
									</button>
									{#if deleteConfirmId === n.id}
										<span class="text-xs text-ink-muted">Delete this node? This can't be undone.</span>
										<button
											type="button"
											class="flex items-center gap-1 rounded-md border border-terracotta px-2 py-1 text-xs font-medium text-terracotta hover:bg-terracotta/10"
											data-testid="mindmap-delete-confirm"
											onclick={() => onDeleteNode(n.id)}
										>
											<Trash2 class="h-3 w-3" aria-hidden="true" /> Delete
										</button>
										<button
											type="button"
											class="text-xs text-ink-faint hover:text-ink-muted"
											onclick={() => (deleteConfirmId = null)}
										>
											Cancel
										</button>
									{:else}
										<button
											type="button"
											class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40"
											data-testid="mindmap-delete-node"
											onclick={() => (deleteConfirmId = n.id)}
										>
											<Trash2 class="h-3 w-3" aria-hidden="true" /> Delete
										</button>
									{/if}
								</div>
							</div>
						</li>
					{/each}
				</ul>
			{/if}

			{#if view === 'list'}
			<div class="mx-auto mt-4 max-w-[38rem] border-t border-hairline pt-3">
				<p class="mb-2 text-xs font-medium tracking-wide text-ink-muted uppercase">Connections</p>

				{#if suggestedConnections.length > 0}
					<p class="mb-1.5 text-[11px] text-ink-faint">
						Suggested — the model's reading of how two insights relate. Confirm or reject.
					</p>
					<ul class="mb-3 flex flex-col gap-2" data-testid="mindmap-suggested-connections">
						{#each suggestedConnections as cn (cn.id)}
							<li
								class="rounded-lg border border-hairline bg-paper px-3 py-2.5"
								data-testid="mindmap-connection"
								data-connection-state={cn.state}
							>
								<p class="text-sm text-ink">
									<span class="font-medium">{cn.from_label}</span>
									<span class="mx-1 text-ink-faint">⟷</span>
									<span class="font-medium">{cn.to_label}</span>
								</p>
								<p
									class="mt-1 flex items-start gap-1.5 text-xs text-ink-muted italic"
									data-testid="mindmap-connection-reasoning"
									data-ai-suggested={cn.ai_suggested}
								>
									<span
										class="mt-0.5 shrink-0 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase not-italic"
									>
										<Sparkles class="mr-0.5 inline h-2.5 w-2.5" aria-hidden="true" />AI
									</span>
									{cn.ai_reasoning}
								</p>
								<div class="mt-2 flex items-center gap-1">
									<button
										type="button"
										class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft"
										data-testid="mindmap-connection-confirm"
										onclick={() => curateConnection(cn.id, 'confirmed')}
									>
										<Check class="h-3 w-3" aria-hidden="true" /> Confirm
									</button>
									<button
										type="button"
										class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40"
										data-testid="mindmap-connection-reject"
										onclick={() => curateConnection(cn.id, 'rejected')}
									>
										<X class="h-3 w-3" aria-hidden="true" /> Reject
									</button>
								</div>
							</li>
						{/each}
					</ul>
				{/if}

				{#if establishedConnections.length > 0}
					<p class="mb-1.5 text-[11px] text-ink-faint">Established — you confirmed these.</p>
					<ul class="flex flex-col gap-1.5" data-testid="mindmap-established-connections">
						{#each establishedConnections as cn (cn.id)}
							<li
								class="rounded-lg border border-sage/30 bg-sage-soft/30 px-3 py-2 text-sm text-ink"
								data-testid="mindmap-connection"
								data-connection-state={cn.state}
							>
								<span class="font-medium">{cn.from_label}</span>
								<span class="mx-1 text-sage-dark">—</span>
								<span class="font-medium">{cn.to_label}</span>
								{#if !cn.ai_suggested}
									<span
										class="ml-1.5 rounded bg-hairline/60 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ink-muted uppercase"
										data-testid="connection-manual"
									>
										yours
									</span>
								{/if}
							</li>
						{/each}
					</ul>
				{/if}
			</div>
			{/if}

			<div class="mx-auto max-w-[38rem]">
				{#if generated}
					<MindmapEgressReceipt {provenance} />
				{/if}
				<ModelAudit activityId={activityId} />
			</div>
		{/if}
	</div>
</div>
