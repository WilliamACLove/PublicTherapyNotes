<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Slice 4a — the per-CLIENT aggregate mindmap: every non-dismissed node across all the client's
	 * sessions in one map, with cross-session connections. Reuses MindmapGraph (graph view) and a lean
	 * read+curate list (accessible fallback). Curation round-trips by id (patchMindmapNode /
	 * patchConnection / saveNodePosition work regardless of which session a node came from). The
	 * client-wide "Suggest connections" proposes links between insights from different sessions. Node
	 * generation stays per-session (in NoteView); this surface is read + connect + curate. Inline
	 * label editing (Task 3) mirrors the per-session view: onPatchNode(id, { clinician_label }),
	 * with aiSuggested keyed on clinician_label == null so the AI marker clears on save.
	 */
	import { untrack } from 'svelte';
	import { Sparkles, Check, X, RotateCcw, Pencil, Trash2 } from '@lucide/svelte';
	import MindmapGraph from './MindmapGraph.svelte';
	import SessionPrep from './SessionPrep.svelte';
	import {
		getClientMindmap, getClientConnections, suggestClientConnections, resetClientLayout,
		patchMindmapNode, patchConnection, saveNodePosition,
		MINDMAP_FRAMEWORKS, DEFAULT_FRAMEWORK, setClientFramework, frameworkCategories,
		deleteMindmapNode, addManualNode, addManualConnection,
		type MindmapNode, type MindmapConnection
	} from '$lib/api/mindmap';
	import { getClient } from '$lib/api/client';
	import { absenceCopy } from '$lib/mindmap/absence';
	import { ui } from '$lib/stores/ui.svelte';

	let { clientId, clientFramework = DEFAULT_FRAMEWORK }: { clientId: string; clientFramework?: string } = $props();
	// `clientFramework` is only the initial seed (and a test-injection seam) — `Shell.svelte` mounts
	// this component without knowing the client's real framework, so the `$effect` below self-fetches
	// the client and overwrites this with the actual persisted `mindmap_framework` once it resolves.
	// Mirrors `NoteView.svelte`'s own `getClient` effect (guarded with the same `cancelled`-flag race
	// guard, same default-framework fallback on error/no-client). Spec B2.
	// svelte-ignore state_referenced_locally
	let framework = $state(clientFramework);
	async function onFrameworkChange(id: string) {
		framework = id;
		try { await setClientFramework(clientId, id); } catch { /* keep local; surfaced by a later reload */ }
	}

	// Slice 5e: the Copy-text header's client label — read off the SAME getClient response this
	// effect already fetches for `framework` (no new fetch), mirroring ClientList's own
	// name-with-identifier-fallback. Empty until the fetch resolves; that just degrades the
	// exported header to "Insight map" in the meantime (see export.ts).
	let clientLabel = $state('');

	$effect(() => {
		const id = clientId;
		let cancelled = false;
		getClient(id)
			.then((c) => {
				if (!cancelled) {
					framework = c.mindmap_framework ?? DEFAULT_FRAMEWORK;
					clientLabel = c.name.trim() || c.identifier;
				}
			})
			.catch(() => {
				if (!cancelled) framework = DEFAULT_FRAMEWORK;
			});
		return () => {
			cancelled = true;
		};
	});

	let nodes = $state<MindmapNode[] | null>(null);
	let connections = $state<MindmapConnection[] | null>(null);
	let loading = $state(false);
	let loadError = $state(false);
	let suggesting = $state(false);
	let suggestError = $state(false);
	let view = $state<'graph' | 'list' | 'prep'>('graph');
	let prepCount = $state(0);
	let editingId = $state<string | null>(null);
	let editValue = $state('');
	function startEditLabel(n: MindmapNode) {
		editingId = n.id;
		editValue = n.clinician_label ?? n.ai_label;
	}
	async function saveLabel(id: string) {
		const v = editValue.trim();
		if (!v) return;
		await onPatchNode(id, { clinician_label: v });
		editingId = null;
	}

	let visibleNodes = $derived((nodes ?? []).filter((n) => n.state !== 'dismissed'));
	let liveNodeCount = $derived(visibleNodes.length);
	let suggestedConnections = $derived((connections ?? []).filter((c) => c.state === 'suggested'));
	let establishedConnections = $derived((connections ?? []).filter((c) => c.state === 'confirmed'));

	let loadedClientId: string | null = null;

	$effect(() => {
		const id = clientId;
		void ui.sourceRevision;
		let cancelled = false;
		untrack(() => {
			// A revision bump is a background refresh of the SAME client: keep the current map
			// on screen rather than blanking it to a skeleton every time she signs a note in
			// another pane. A client switch is a real load and still shows the skeleton.
			const isRefresh = loadedClientId === id;
			if (!isRefresh) loading = true;
			loadError = false;
			Promise.all([getClientMindmap(id), getClientConnections(id)])
				.then(([n, c]) => {
					if (!cancelled) {
						nodes = n;
						connections = c;
						loadedClientId = id;
					}
				})
				.catch(() => { if (!cancelled) loadError = true; })
				.finally(() => { if (!cancelled) loading = false; });
		});
		return () => { cancelled = true; };
	});

	async function onPatchNode(id: string, patch: { state?: string; clinician_label?: string; category?: string }) {
		const updated = await patchMindmapNode(id, patch as Parameters<typeof patchMindmapNode>[1]);
		nodes = (nodes ?? []).map((n) => (n.id === id ? updated : n));
	}
	async function onPatchConnection(id: string, state: 'confirmed' | 'rejected') {
		const updated = await patchConnection(id, state);
		connections = state === 'rejected'
			? (connections ?? []).filter((c) => c.id !== id)
			: (connections ?? []).map((c) => (c.id === id ? updated : c));
	}
	async function onSavePosition(id: string, x: number, y: number) {
		const updated = await saveNodePosition(id, x, y);
		nodes = (nodes ?? []).map((n) => (n.id === id ? updated : n));
	}
	async function onResetLayout() {
		nodes = await resetClientLayout(clientId);
	}
	async function onSuggest() {
		suggesting = true;
		suggestError = false;
		try {
			connections = await suggestClientConnections(clientId);
		} catch {
			suggestError = true;
		} finally {
			suggesting = false;
		}
	}

	// Slice 5d: delete is permanent (hard-delete, cascades quotes+connections) — gated behind its
	// own confirm step, mirroring the destructive-confirm pattern used elsewhere (e.g. NoteView's
	// Delete draft / this per-session Mindmap's own delete). Keyed by node id.
	let deleteConfirmId = $state<string | null>(null);
	let deleteError = $state(false);
	async function onDeleteNode(id: string) {
		deleteError = false;
		try {
			await deleteMindmapNode(id);
			nodes = (nodes ?? []).filter((n) => n.id !== id);
			connections = (connections ?? []).filter((c) => c.from_node_id !== id && c.to_node_id !== id);
		} catch {
			deleteError = true;
		} finally {
			deleteConfirmId = null;
		}
	}

	// Slice 5d: "+ Add node" — a clinician-authored insight, no quote, highest-trust tier.
	let addingNode = $state(false);
	let newNodeLabel = $state('');
	let newNodeCategory = $state('');
	let addNodeError = $state(false);
	function openAddNode() {
		addingNode = true;
		newNodeLabel = '';
		newNodeCategory = frameworkCategories(framework)[0] ?? '';
		addNodeError = false;
	}
	async function saveNewNode() {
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
		if (!newConnFrom || !newConnTo || newConnFrom === newConnTo) return;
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
</script>

<div class="mx-auto w-full max-w-4xl" data-testid="client-mindmap">
	<div class="mb-3 flex items-center justify-between gap-3">
		<div>
			<h2 class="font-display text-lg font-medium text-ink">Insight map</h2>
			<p class="text-xs text-ink-faint">This client's insights across all sessions — quotes are verbatim from the notes you approved; AI-suggested labels and links are the model's reading, yours to confirm — anything you add yourself is your own.</p>
		</div>
		<div class="flex items-center gap-2">
			<label class="flex items-center gap-1 text-xs text-ink-muted">
				Framework
				<select class="rounded border border-hairline bg-paper px-1.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-sage"
					data-testid="client-mindmap-framework" value={framework}
					onchange={(e) => onFrameworkChange(e.currentTarget.value)}>
					{#each Object.entries(MINDMAP_FRAMEWORKS) as [id, f] (id)}<option value={id}>{f.name}</option>{/each}
				</select>
			</label>
			<div class="inline-flex rounded-lg border border-hairline p-0.5 text-xs" role="tablist">
				<button type="button" role="tab" aria-selected={view === 'graph'}
					class={'rounded-md px-2.5 py-1 ' + (view === 'graph' ? 'bg-sage-soft font-medium text-sage-dark' : 'text-ink-muted')}
					data-testid="client-mindmap-view-graph" onclick={() => (view = 'graph')}>Graph</button>
				<button type="button" role="tab" aria-selected={view === 'list'}
					class={'rounded-md px-2.5 py-1 ' + (view === 'list' ? 'bg-sage-soft font-medium text-sage-dark' : 'text-ink-muted')}
					data-testid="client-mindmap-view-list" onclick={() => (view = 'list')}>List</button>
				<button type="button" role="tab" aria-selected={view === 'prep'}
					class={'rounded-md px-2.5 py-1 ' + (view === 'prep' ? 'bg-sage-soft font-medium text-sage-dark' : 'text-ink-muted')}
					data-testid="client-mindmap-view-prep" onclick={() => (view = 'prep')}>
					Prep{#if prepCount > 0}<span class="ml-1 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-sage px-1 text-[10px] font-semibold text-white" data-testid="client-mindmap-prep-badge">{prepCount}</span>{/if}
				</button>
			</div>
			<button type="button"
				class="shrink-0 rounded-md border border-sage/40 bg-sage-soft px-2.5 py-1.5 text-xs font-medium text-sage-dark hover:bg-sage-soft/70 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="client-mindmap-suggest" disabled={suggesting || liveNodeCount < 2} onclick={onSuggest}>
				{suggesting ? 'Suggesting…' : 'Suggest connections'}
			</button>
			<button type="button"
				class="rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40"
				data-testid="mindmap-add-node" onclick={openAddNode}>+ Add node</button>
			<button type="button"
				class="rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 disabled:opacity-50"
				data-testid="mindmap-add-connection" disabled={liveNodeCount < 2}
				title={liveNodeCount < 2 ? 'Need at least two insights to connect' : ''}
				onclick={openAddConnection}>+ Add connection</button>
		</div>
	</div>
	<p class="mb-3 text-[11px] text-ink-faint">The category lens the model suggests from. Applies to new insights — existing nodes keep their categories.</p>

	{#if suggestError}
		<p class="mb-2 text-xs text-terracotta" data-testid="client-mindmap-suggest-error">Couldn't suggest connections — try again.</p>
	{/if}

	{#if addingNode}
		<div class="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-hairline bg-paper px-3 py-2.5">
			<input type="text"
				class="min-w-[10rem] flex-1 rounded border border-hairline bg-paper px-1.5 py-1 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
				data-testid="manual-node-label" placeholder="In your own words…"
				bind:value={newNodeLabel} />
			<select
				class="rounded border border-hairline bg-paper px-1.5 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-sage"
				data-testid="manual-node-category" value={newNodeCategory}
				onchange={(e) => (newNodeCategory = e.currentTarget.value)}>
				{#each frameworkCategories(framework) as c (c)}<option value={c}>{c}</option>{/each}
			</select>
			<button type="button"
				class="rounded-md border border-sage/40 bg-sage-soft px-2.5 py-1.5 text-xs font-medium text-sage-dark hover:bg-sage-soft/70 disabled:opacity-50"
				data-testid="manual-node-save" disabled={!newNodeLabel.trim()} onclick={saveNewNode}>Save</button>
			<button type="button" class="text-xs text-ink-faint hover:text-ink-muted"
				onclick={() => (addingNode = false)}>Cancel</button>
			{#if addNodeError}
				<p class="w-full text-xs text-terracotta" data-testid="mindmap-add-node-error">Couldn't add this node — try again.</p>
			{/if}
		</div>
	{/if}

	{#if addingConnection}
		<div class="mb-3 flex flex-wrap items-center gap-2 rounded-lg border border-hairline bg-paper px-3 py-2.5">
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
				<p class="w-full text-xs text-terracotta" data-testid="mindmap-add-connection-error">Couldn't add this connection — try again.</p>
			{/if}
		</div>
	{/if}

	{#if deleteError}
		<p class="mb-2 text-xs text-terracotta" data-testid="mindmap-delete-error">Couldn't delete that node — try again.</p>
	{/if}

	{#if view === 'prep'}
		<SessionPrep {clientId} onCount={(n) => (prepCount = n)} />
	{:else if loading}
		<p class="text-ink-faint" data-testid="client-mindmap-loading">Loading…</p>
	{:else if loadError}
		<p class="text-terracotta" data-testid="client-mindmap-error">Couldn't load this client's map.</p>
	{:else if visibleNodes.length === 0}
		<p class="rounded-xl border border-dashed border-hairline p-6 text-sm text-ink-muted" data-testid="client-mindmap-empty">
			No insights yet. Open a session and use its Mindmap to surface grounded insights — they'll gather here across sessions.
		</p>
	{:else if view === 'graph'}
		<MindmapGraph nodes={nodes ?? []} connections={connections ?? []}
			{onPatchNode} {onPatchConnection} {onSavePosition} {onResetLayout} {onDeleteNode}
			title={clientLabel} />
	{:else}
		<ul class="flex flex-col gap-2" data-testid="client-mindmap-list">
			{#each visibleNodes as n (n.id)}
				{@const displayLabel = n.clinician_label ?? n.ai_label}
				{@const aiSuggested = n.clinician_label == null}
				<li class="rounded-lg border border-hairline bg-paper px-3 py-2.5" data-testid="client-mindmap-node" data-node-state={n.state} data-origin={n.origin ?? 'ai'}>
					<div class="flex items-start justify-between gap-2">
						<div class="flex flex-col gap-1">
							<span class="w-fit rounded bg-hairline/60 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ink-muted uppercase">{n.category}</span>
							{#if editingId === n.id}
								<div class="flex items-center gap-1.5">
									<input type="text"
										class="flex-1 rounded border border-hairline bg-paper px-1.5 py-1 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
										data-testid="client-mindmap-label-input" bind:value={editValue} />
									<button type="button" class="rounded p-1 text-sage hover:bg-sage-soft"
										data-testid="client-mindmap-label-save" onclick={() => saveLabel(n.id)}>
										<Check class="h-3.5 w-3.5" aria-hidden="true" />
									</button>
									<button type="button" class="rounded p-1 text-ink-faint hover:bg-hairline/60"
										data-testid="client-mindmap-label-cancel" onclick={() => (editingId = null)}>
										<X class="h-3.5 w-3.5" aria-hidden="true" />
									</button>
								</div>
							{:else}
								<p class="flex items-center gap-1.5 text-sm text-ink" data-testid="client-mindmap-node-label" data-ai-suggested={aiSuggested}>
									{displayLabel}
									{#if n.origin === 'clinician'}
										<span class="inline-flex items-center gap-0.5 rounded bg-sage-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-sage-dark uppercase" data-testid="node-your-note">Your note</span>
									{:else if aiSuggested}
										<span class="inline-flex items-center gap-0.5 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase"><Sparkles class="h-2.5 w-2.5" aria-hidden="true" />AI</span>
									{/if}
								</p>
							{/if}
							{#if n.origin === 'clinician'}
								<p class="text-xs text-ink-faint">Written by you</p>
							{:else if n.quote}
								<blockquote class="border-l-2 border-hairline pl-2 text-xs text-ink-muted italic">
									&ldquo;{n.quote}&rdquo; <span class="not-italic text-ink-faint">{n.session_date ? `— from session ${n.session_date}` : '— session date not recorded'}</span>
								</blockquote>
								{#if (n.session_count ?? 1) > 1}
									<span class="w-fit rounded bg-sage-soft px-1.5 py-0.5 text-[10px] font-medium text-sage-dark" data-testid="mindmap-node-weight">supported by {n.session_count} sessions</span>
								{/if}
							{:else}
								<p class="text-xs text-ink-faint" data-testid="client-mindmap-quote-absent">
									{absenceCopy(n.source_absence)}
								</p>
							{/if}
						</div>
						<div class="flex shrink-0 items-center gap-1">
							{#if n.state !== 'confirmed'}
								<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage" onclick={() => onPatchNode(n.id, { state: 'confirmed' })}><Check class="h-3 w-3" aria-hidden="true" /> Confirm</button>
							{/if}
							{#if editingId !== n.id}
								<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" data-testid="client-mindmap-edit-label-toggle" onclick={() => startEditLabel(n)}><Pencil class="h-3 w-3" aria-hidden="true" /> Edit label</button>
							{/if}
							<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" onclick={() => onPatchNode(n.id, { state: 'dismissed' })}><X class="h-3 w-3" aria-hidden="true" /> Dismiss</button>
							{#if deleteConfirmId === n.id}
								<span class="text-xs text-ink-muted">Delete this node? This can't be undone.</span>
								<button type="button" class="flex items-center gap-1 rounded-md border border-terracotta px-2 py-1 text-xs font-medium text-terracotta hover:bg-terracotta/10 focus-visible:ring-2 focus-visible:ring-sage" data-testid="mindmap-delete-confirm" onclick={() => onDeleteNode(n.id)}><Trash2 class="h-3 w-3" aria-hidden="true" /> Delete</button>
								<button type="button" class="text-xs text-ink-faint hover:text-ink-muted" onclick={() => (deleteConfirmId = null)}>Cancel</button>
							{:else}
								<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" data-testid="mindmap-delete-node" onclick={() => (deleteConfirmId = n.id)}><Trash2 class="h-3 w-3" aria-hidden="true" /> Delete</button>
							{/if}
						</div>
					</div>
				</li>
			{/each}

			{#if suggestedConnections.length > 0}
				<li class="mt-2 text-[11px] font-medium tracking-wide text-ink-muted uppercase">Suggested connections</li>
				{#each suggestedConnections as c (c.id)}
					<li class="rounded-lg border border-hairline bg-paper px-3 py-2.5" data-testid="client-mindmap-connection" data-connection-state={c.state}>
						<p class="text-sm text-ink"><span class="font-medium">{c.from_label}</span> <span class="mx-1 text-ink-faint">⟷</span> <span class="font-medium">{c.to_label}</span></p>
						<p class="mt-1 flex items-start gap-1.5 text-xs text-ink-muted italic" data-ai-suggested={c.ai_suggested}><span class="mt-0.5 shrink-0 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase not-italic">AI</span>{c.ai_reasoning}</p>
						<div class="mt-2 flex items-center gap-1">
							<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage" onclick={() => onPatchConnection(c.id, 'confirmed')}><Check class="h-3 w-3" aria-hidden="true" /> Confirm</button>
							<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" onclick={() => onPatchConnection(c.id, 'rejected')}><X class="h-3 w-3" aria-hidden="true" /> Reject</button>
						</div>
					</li>
				{/each}
			{/if}
			{#if establishedConnections.length > 0}
				<li class="mt-2 text-[11px] font-medium tracking-wide text-ink-muted uppercase">Established connections</li>
				{#each establishedConnections as c (c.id)}
					<li class="rounded-lg border border-sage/30 bg-sage-soft/30 px-3 py-2 text-sm text-ink" data-testid="client-mindmap-connection" data-connection-state={c.state}>
						<span class="font-medium">{c.from_label}</span> <span class="mx-1 text-sage-dark">—</span> <span class="font-medium">{c.to_label}</span>
						{#if !c.ai_suggested}
							<span class="ml-1.5 rounded bg-hairline/60 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ink-muted uppercase" data-testid="connection-manual">yours</span>
						{/if}
					</li>
				{/each}
			{/if}
		</ul>

		<div class="mt-3">
			<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" onclick={onResetLayout}><RotateCcw class="h-3 w-3" aria-hidden="true" /> Reset arrangement</button>
		</div>
	{/if}
</div>
