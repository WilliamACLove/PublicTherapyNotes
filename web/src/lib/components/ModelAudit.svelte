<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Opt-in, collapsed-by-default "what the AI saw" panel. On expand, lazily fetches the
	 * draft's captured prompt<->response audit. Synthesis is headlined; the other calls are
	 * expandable. The response is rendered as note blocks; the SENT payload is shown as
	 * faithful monospace (exact bytes). For cloud, an (i) affordance reveals the local
	 * rehydration (substitutions + the model's raw placeholder response) — the proof that no
	 * identifying information left the device. Purged server-side on Sign/Delete -> "cleared".
	 *
	 * Fix wave (2026-08-02): the synthesis payload embeds the capture verbatim after
	 * "ORIGINAL SESSION CONTENT:" — before this fix a cache fetched once on first expand and
	 * kept forever would go on showing that verbatim text after a `deleteSource` call had
	 * repainted the panel below to "You deleted this...". Same invalidation-token idiom
	 * `SourcePanel` uses (`SourcePanel.svelte:87-130`): a token of `${activityId}:${ui.sourceRevision}`,
	 * an effect that drops the cache on ANY change to either half (closed: drop and wait for the
	 * next expand; open: drop and re-fetch), and a monotonic fetch id so a slow response for a
	 * superseded token can never repopulate the cache that was dropped out from under it.
	 */
	import { untrack } from 'svelte';
	import { ChevronDown, ChevronRight, Info } from '@lucide/svelte';
	import { getAudit, type ModelAuditCall, type ModelAuditView } from '$lib/api/activities';
	import { providerLabel } from '$lib/api/models';
	import { toBlocks } from '$lib/note-blocks';
	import { ui } from '$lib/stores/ui.svelte';

	let { activityId }: { activityId: string } = $props();

	let open = $state(false);
	let view = $state<ModelAuditView | null>(null);
	let loading = $state(false);
	let error = $state(false);
	let expandedCalls = $state<Record<number, boolean>>({});
	let rehydrationOpen = $state<Record<number, boolean>>({});

	/** Which (activity, source-state) the cached `view` belongs to — same shape as
	 *  `SourcePanel.loadedFor`. */
	let loadedFor = $state<string | null>(null);
	/** Monotonic fetch id — a response that is not the newest is discarded. */
	let fetchSeq = 0;

	const token = $derived(`${activityId}:${ui.sourceRevision}`);

	async function load() {
		const mine = ++fetchSeq;
		const want = token;
		loading = true;
		error = false;
		try {
			const next = await getAudit(activityId);
			if (mine !== fetchSeq) return; // superseded by a newer activity or revision
			view = next;
			loadedFor = want;
		} catch {
			if (mine !== fetchSeq) return;
			error = true;
		} finally {
			if (mine === fetchSeq) loading = false;
		}
	}

	/** Invalidate when the subject or the source state changes — see `SourcePanel`'s twin effect
	 *  for the full rationale. Closed: drop the cache and stop, the next expand re-reads. Open:
	 *  drop and re-fetch immediately, since the panel is currently on screen. */
	$effect(() => {
		void activityId;
		void ui.sourceRevision;
		untrack(() => {
			if (loadedFor === token) return;
			++fetchSeq;
			loading = false;
			view = null;
			error = false;
			expandedCalls = {};
			rehydrationOpen = {};
			if (open) void load();
		});
	});

	async function toggle() {
		open = !open;
		if (open && loadedFor !== token && !loading) await load();
	}

	const REST_ORDER = ['analysis:modalities', 'analysis:engagement', 'verification-judge', 'safety-scan'];
	let synthesis = $derived(view?.calls.find((c) => c.label === 'synthesis') ?? null);
	let rest = $derived(
		(view?.calls ?? [])
			.map((c, i) => ({ c, i }))
			.filter(({ c }) => c.label !== 'synthesis')
			.sort((a, b) => REST_ORDER.indexOf(a.c.label) - REST_ORDER.indexOf(b.c.label))
	);

	function labelText(label: string): string {
		return { 'analysis:modalities': 'Preliminary analysis — modalities',
			'analysis:engagement': 'Preliminary analysis — engagement',
			'verification-judge': 'Verification judge', 'safety-scan': 'Safety scan',
			'mindmap-extract': 'Mindmap — insights', 'mindmap-reinforce': 'Mindmap — reinforcements',
			synthesis: 'Note generation' }[label] ?? label;
	}
</script>

<div class="mt-3 rounded-xl border border-hairline bg-panel" data-testid="model-audit">
	<button type="button" class="flex w-full items-center gap-1.5 px-4 py-2.5 text-left text-xs font-medium tracking-wide text-ink-muted uppercase"
		data-testid="model-audit-toggle" aria-expanded={open} aria-controls={`model-audit-panel-${activityId}`} onclick={toggle}>
		{#if open}<ChevronDown class="h-3.5 w-3.5" aria-hidden="true" />{:else}<ChevronRight class="h-3.5 w-3.5" aria-hidden="true" />{/if}
		What the AI saw — full prompt &amp; response
	</button>

	<div id={`model-audit-panel-${activityId}`} class={open ? 'border-t border-hairline px-4 py-3 text-sm' : ''}>
		{#if open}
			{#if loading}
				<p class="text-ink-faint">Loading…</p>
			{:else if error}
				<p class="text-terracotta">Couldn't load the audit trail.</p>
			{:else if view?.status === 'cleared'}
				<p class="text-ink-muted" data-testid="model-audit-cleared">
					The full prompt &amp; response were cleared when this note was signed.
				</p>
			{:else if view?.status === 'unavailable'}
				<!-- Fix wave (2026-08-02): this note has never been signed — "cleared ... when signed"
				     would name an event that hasn't happened. This copy names no event, just the
				     current fact, true whether the audit was never generated or its source was
				     deleted on demand (the server itself can't tell those apart — see get_audit). -->
				<p class="text-ink-muted" data-testid="model-audit-unavailable">
					The full prompt &amp; response are no longer stored for this note.
				</p>
			{:else if synthesis}
				{@render callView(synthesis, -1, true)}
				{#each rest as { c, i } (i)}
					<div class="mt-2 border-t border-hairline pt-2">
						<button type="button" class="flex items-center gap-1 text-xs text-ink-faint hover:text-ink-muted"
							onclick={() => (expandedCalls = { ...expandedCalls, [i]: !expandedCalls[i] })}
							aria-expanded={expandedCalls[i] ?? false}>
							{#if expandedCalls[i]}<ChevronDown class="h-3 w-3" />{:else}<ChevronRight class="h-3 w-3" />{/if}
							{labelText(c.label)}
						</button>
						{#if expandedCalls[i]}{@render callView(c, i, false)}{/if}
					</div>
				{/each}
			{/if}
		{/if}
	</div>
</div>

{#snippet callView(c: ModelAuditCall, idx: number, headline: boolean)}
	<div class="flex flex-col gap-2" data-testid="model-audit-call" data-label={c.label} data-egress={c.egress}>
		<div>
			<p class="text-xs font-medium text-ink-muted">
				{c.egress ? `Sent to ${providerLabel(c.provider)} — anonymized` : 'Sent to the local model — on equipment you control'}
			</p>
			<pre class="mt-1 max-h-64 overflow-auto rounded border border-hairline bg-paper p-2 text-xs whitespace-pre-wrap"
				data-testid="model-audit-sent">{c.sent}</pre>
			{#if c.egress && c.entities_redacted > 0}
				<p class="mt-0.5 text-xs text-ochre">{c.entities_redacted} identifier{c.entities_redacted === 1 ? '' : 's'} removed before this was sent.</p>
			{/if}
		</div>
		<div>
			<p class="flex items-center gap-1.5 text-xs font-medium text-ink-muted">
				Model response
				{#if c.substitutions.length > 0}
					<button type="button" class="flex items-center gap-0.5 text-ink-faint hover:text-sage"
						data-testid="model-audit-rehydration"
						onclick={() => (rehydrationOpen = { ...rehydrationOpen, [idx]: !rehydrationOpen[idx] })}>
						<Info class="h-3 w-3" aria-hidden="true" />
						{c.substitutions.length} term{c.substitutions.length === 1 ? '' : 's'} rehydrated on equipment you control
					</button>
				{/if}
			</p>
			<div class="mt-1 flex flex-col gap-2 rounded border border-hairline bg-paper p-2 text-xs" data-testid="model-audit-response">
				{#each toBlocks(c.response) as b, i (i)}
					<div>{#if b.heading}<span class="font-semibold text-sage-dark">{b.heading}</span><br />{/if}<span class="whitespace-pre-wrap">{b.body}</span></div>
				{/each}
			</div>
			{#if c.substitutions.length > 0 && rehydrationOpen[idx]}
				<div class="mt-1 rounded border border-hairline bg-panel p-2 text-xs text-ink-muted">
					<p>The cloud model only ever saw and returned placeholders; every real name was restored on equipment you control:</p>
					<ul class="mt-1 flex flex-col gap-0.5">
						{#each c.substitutions as s (s.placeholder)}<li><code>{s.placeholder}</code> → {s.replacement}</li>{/each}
					</ul>
					{#if c.raw_response}
						<p class="mt-1.5 font-medium">The model's raw response (before rehydration):</p>
						<pre class="mt-1 max-h-48 overflow-auto whitespace-pre-wrap" data-testid="model-audit-raw-response">{c.raw_response}</pre>
					{/if}
				</div>
			{/if}
		</div>
	</div>
{/snippet}
