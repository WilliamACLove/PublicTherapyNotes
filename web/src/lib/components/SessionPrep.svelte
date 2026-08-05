<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Slice 4b — Session-Prep: a per-client curation queue of everything awaiting a clinician glance
	 * (unconfirmed nodes + suggested reinforcements + suggested connections). Items whose session_date
	 * equals the client's LATEST session date are "new this session"; older-or-null-dated items are
	 * "unfinished threads" (a null date NEVER claims "this session" — the Slice-4a honesty lesson).
	 * Suggested connections are inherently cross-session → their own group. Every action round-trips
	 * the API, then the item leaves the queue (self-shrinking; no optimistic drift). A partial fetch
	 * failure shows an honest error, never an empty "all clear" queue. Honesty on `data-*`, never color.
	 */
	import { untrack } from 'svelte';
	import { Check, X, Sparkles, Pencil, RefreshCw } from '@lucide/svelte';
	import {
		getClientMindmap, getClientReinforcements, getClientConnections,
		patchMindmapNode, patchReinforcement, patchConnection,
		type MindmapNode, type MindmapReinforcement, type MindmapConnection
	} from '$lib/api/mindmap';
	import { absenceCopy } from '$lib/mindmap/absence';
	import { ui } from '$lib/stores/ui.svelte';

	let { clientId, onCount }: { clientId: string; onCount?: (n: number) => void } = $props();

	let nodes = $state<MindmapNode[]>([]);
	let reinforcements = $state<MindmapReinforcement[]>([]);
	let connections = $state<MindmapConnection[]>([]);
	let loading = $state(false);
	let loadError = $state(false);
	let editingId = $state<string | null>(null);
	let editValue = $state('');

	let unconfirmedNodes = $derived(nodes.filter((n) => n.state === 'unconfirmed'));
	let suggestedReinf = $derived(reinforcements.filter((r) => r.state === 'suggested'));
	let suggestedConns = $derived(connections.filter((c) => c.state === 'suggested'));
	let total = $derived(unconfirmedNodes.length + suggestedReinf.length + suggestedConns.length);

	/** The client's latest known session date (max non-null across unconfirmed nodes AND suggested
	 * reinforcements — connections are excluded, they're legitimately cross-session). A session that
	 * yields only reinforcements (no new node) must still be able to claim "new this session".
	 * Used only to LABEL new-vs-unfinished; a null-dated item can never equal it, so it never lands
	 * in "new". */
	let latestDate = $derived(
		[...unconfirmedNodes.map((n) => n.session_date), ...suggestedReinf.map((r) => r.session_date)]
			.filter((d): d is string => !!d).sort().at(-1) ?? null
	);
	let newNodes = $derived(unconfirmedNodes.filter((n) => n.session_date && n.session_date === latestDate));
	let oldNodes = $derived(unconfirmedNodes.filter((n) => !(n.session_date && n.session_date === latestDate)));
	let newReinf = $derived(suggestedReinf.filter((r) => r.session_date && r.session_date === latestDate));
	let oldReinf = $derived(suggestedReinf.filter((r) => !(r.session_date && r.session_date === latestDate)));

	let loadedClientId: string | null = null;

	$effect(() => {
		const id = clientId;
		void ui.sourceRevision;
		let cancelled = false;
		untrack(() => {
			// A revision bump is a background refresh of the SAME client: keep the current queue
			// on screen rather than blanking it to a skeleton every time she signs a note in
			// another pane. A client switch is a real load and still shows the skeleton.
			const isRefresh = loadedClientId === id;
			if (!isRefresh) loading = true;
			loadError = false;
			Promise.all([getClientMindmap(id), getClientReinforcements(id), getClientConnections(id)])
				.then(([n, r, c]) => {
					if (!cancelled) {
						nodes = n;
						reinforcements = r;
						connections = c;
						loadedClientId = id;
					}
				})
				.catch(() => { if (!cancelled) loadError = true; })
				.finally(() => { if (!cancelled) loading = false; });
		});
		return () => { cancelled = true; };
	});

	$effect(() => { onCount?.(total); });

	async function confirmNode(n: MindmapNode) {
		const u = await patchMindmapNode(n.id, { state: 'confirmed' });
		nodes = nodes.map((x) => (x.id === n.id ? u : x));
	}
	async function dismissNode(n: MindmapNode) {
		const u = await patchMindmapNode(n.id, { state: 'dismissed' });
		nodes = nodes.map((x) => (x.id === n.id ? u : x));
	}
	function startEdit(n: MindmapNode) { editingId = n.id; editValue = n.clinician_label ?? n.ai_label; }
	async function saveEdit(n: MindmapNode) {
		const v = editValue.trim();
		if (!v) return;
		const u = await patchMindmapNode(n.id, { clinician_label: v });
		nodes = nodes.map((x) => (x.id === n.id ? u : x));
		editingId = null;
	}
	async function curateReinf(r: MindmapReinforcement, state: 'confirmed' | 'rejected') {
		const u = await patchReinforcement(r.id, state);
		reinforcements = reinforcements.map((x) => (x.id === r.id ? u : x));
	}
	async function curateConn(c: MindmapConnection, state: 'confirmed' | 'rejected') {
		const u = await patchConnection(c.id, state);
		connections = connections.map((x) => (x.id === c.id ? u : x));
	}
</script>

{#snippet nodeRow(n: MindmapNode)}
	<li class="rounded-lg border border-hairline bg-paper px-3 py-2.5" data-testid="session-prep-node" data-node-state={n.state}>
		<div class="flex items-start justify-between gap-2">
			<div class="flex flex-col gap-1">
				<span class="w-fit rounded bg-hairline/60 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ink-muted uppercase">{n.category}</span>
				{#if editingId === n.id}
					<div class="flex items-center gap-1.5">
						<input type="text" class="flex-1 rounded border border-hairline bg-paper px-1.5 py-1 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage" data-testid="session-prep-label-input" bind:value={editValue} />
						<button type="button" class="rounded p-1 text-sage hover:bg-sage-soft" data-testid="session-prep-label-save" onclick={() => saveEdit(n)}><Check class="h-3.5 w-3.5" aria-hidden="true" /></button>
						<button type="button" class="rounded p-1 text-ink-faint hover:bg-hairline/60" onclick={() => (editingId = null)}><X class="h-3.5 w-3.5" aria-hidden="true" /></button>
					</div>
				{:else}
					<p class="flex items-center gap-1.5 text-sm text-ink" data-ai-suggested={n.origin !== 'clinician' && n.state !== 'confirmed'}>
						{n.clinician_label ?? n.ai_label}
						{#if n.origin === 'clinician'}
							<span class="inline-flex items-center gap-0.5 rounded bg-sage-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-sage-dark uppercase" data-testid="node-your-note">Your note</span>
						{:else if n.state !== 'confirmed'}
							<span class="inline-flex items-center gap-0.5 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase"><Sparkles class="h-2.5 w-2.5" aria-hidden="true" />AI</span>
						{/if}
					</p>
				{/if}
				{#if n.origin === 'clinician'}
					<p class="text-xs text-ink-faint">Written by you</p>
				{:else if n.quote}
					<blockquote class="border-l-2 border-hairline pl-2 text-xs text-ink-muted italic">&ldquo;{n.quote}&rdquo; <span class="not-italic text-ink-faint">{n.session_date ? `— session ${n.session_date}` : '— session date not recorded'}</span></blockquote>
				{:else}
					<p class="text-xs text-ink-faint" data-testid="session-prep-quote-absent">
						{absenceCopy(n.source_absence)}
					</p>
				{/if}
			</div>
			<div class="flex shrink-0 items-center gap-1">
				<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage" data-testid="session-prep-node-confirm" onclick={() => confirmNode(n)}><Check class="h-3 w-3" aria-hidden="true" /> Confirm</button>
				{#if editingId !== n.id}<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" onclick={() => startEdit(n)}><Pencil class="h-3 w-3" aria-hidden="true" /> Edit label</button>{/if}
				<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" onclick={() => dismissNode(n)}><X class="h-3 w-3" aria-hidden="true" /> Dismiss</button>
			</div>
		</div>
	</li>
{/snippet}

{#snippet reinfRow(r: MindmapReinforcement)}
	<li class="rounded-lg border border-hairline bg-paper px-3 py-2.5" data-testid="session-prep-reinforcement" data-reinforcement-state={r.state}>
		<p class="flex items-center gap-1.5 text-xs text-ink-muted"><RefreshCw class="h-3 w-3 text-sage-dark" aria-hidden="true" /> reinforces <span class="font-medium text-ink">{r.target_label}</span></p>
		<blockquote class="mt-1 border-l-2 border-sage bg-sage-soft/40 py-1 pl-2 text-sm text-ink">&ldquo;{r.quote}&rdquo; <span class="text-[11px] text-ink-faint not-italic">{r.session_date ? `— session ${r.session_date}` : '— session date not recorded'}</span></blockquote>
		<p class="mt-1 flex items-start gap-1.5 text-xs text-ink-muted italic" data-ai-suggested={true}><span class="mt-0.5 shrink-0 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase not-italic">AI</span>{r.ai_reasoning}</p>
		<div class="mt-2 flex items-center gap-1">
			<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage" data-testid="session-prep-reinforcement-confirm" onclick={() => curateReinf(r, 'confirmed')}><Check class="h-3 w-3" aria-hidden="true" /> Confirm</button>
			<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" data-testid="session-prep-reinforcement-reject" onclick={() => curateReinf(r, 'rejected')}><X class="h-3 w-3" aria-hidden="true" /> Reject</button>
		</div>
	</li>
{/snippet}

<div class="mx-auto w-full max-w-3xl" data-testid="session-prep">
	{#if loading}
		<p class="text-ink-faint" data-testid="session-prep-loading">Loading…</p>
	{:else if loadError}
		<p class="text-terracotta" data-testid="session-prep-error">Couldn't load this client's review queue — try again.</p>
	{:else if total === 0}
		<p class="rounded-xl border border-dashed border-hairline p-6 text-sm text-ink-muted" data-testid="session-prep-empty">Nothing to review — every insight, reinforcement, and connection here has been curated.</p>
	{:else}
		{#if newNodes.length || newReinf.length}
			<section data-testid="session-prep-new" class="mb-4">
				<h3 class="mb-2 text-[11px] font-semibold tracking-wide text-ink-muted uppercase">New this session{latestDate ? ` (${latestDate})` : ''}</h3>
				<ul class="flex flex-col gap-2">
					{#each newNodes as n (n.id)}{@render nodeRow(n)}{/each}
					{#each newReinf as r (r.id)}{@render reinfRow(r)}{/each}
				</ul>
			</section>
		{/if}
		{#if oldNodes.length || oldReinf.length}
			<section data-testid="session-prep-unfinished" class="mb-4">
				<h3 class="mb-2 text-[11px] font-semibold tracking-wide text-ink-muted uppercase">Unfinished threads</h3>
				<ul class="flex flex-col gap-2">
					{#each oldNodes as n (n.id)}{@render nodeRow(n)}{/each}
					{#each oldReinf as r (r.id)}{@render reinfRow(r)}{/each}
				</ul>
			</section>
		{/if}
		{#if suggestedConns.length}
			<section data-testid="session-prep-connections" class="mb-4">
				<h3 class="mb-2 text-[11px] font-semibold tracking-wide text-ink-muted uppercase">Suggested connections</h3>
				<ul class="flex flex-col gap-2">
					{#each suggestedConns as c (c.id)}
						<li class="rounded-lg border border-hairline bg-paper px-3 py-2.5" data-testid="session-prep-connection" data-connection-state={c.state}>
							<p class="text-sm text-ink"><span class="font-medium">{c.from_label}</span> <span class="mx-1 text-ink-faint">⟷</span> <span class="font-medium">{c.to_label}</span></p>
							<p class="mt-1 flex items-start gap-1.5 text-xs text-ink-muted italic" data-ai-suggested={c.ai_suggested}><span class="mt-0.5 shrink-0 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase not-italic">AI</span>{c.ai_reasoning}</p>
							<div class="mt-2 flex items-center gap-1">
								<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage" onclick={() => curateConn(c, 'confirmed')}><Check class="h-3 w-3" aria-hidden="true" /> Confirm</button>
								<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage" onclick={() => curateConn(c, 'rejected')}><X class="h-3 w-3" aria-hidden="true" /> Reject</button>
							</div>
						</li>
					{/each}
				</ul>
			</section>
		{/if}
	{/if}
</div>
