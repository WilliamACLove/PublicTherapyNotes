<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Left-pane activity history for the selected client. Fetches the client's activities
	 * (owner-scoped server-side), groups amendment chains, sorts newest-first by session
	 * date, and lets the clinician reopen a past note in the center pane by selecting it
	 * (ui.selectActivity). "New note" clears the selection back to the compose surface.
	 *
	 * Re-fetches whenever the selected client changes OR ui.notesRevision ticks (a note was
	 * created, signed, or amended elsewhere) so the list stays live during a session. A
	 * fetch token guards against a slow response for a client the clinician has since left.
	 */
	import { History, Lock, Pencil, ChevronRight, ChevronDown } from '@lucide/svelte';
	import { listActivities, type ActivityStatus } from '$lib/api/activities';
	import { ApiError } from '$lib/api/http';
	import { ui } from '$lib/stores/ui.svelte';
	import { buildHistory, formatSessionDate, rowDate, type HistoryChain } from '$lib/history';

	let chains = $state<HistoryChain[]>([]);
	let loading = $state(false);
	let loadError = $state<string | null>(null);
	let expanded = $state<Record<string, boolean>>({});
	let fetchToken = 0;

	$effect(() => {
		const clientId = ui.selectedClientId;
		void ui.notesRevision; // re-fetch when the activity set changes

		if (!clientId) {
			fetchToken += 1;
			chains = [];
			loadError = null;
			loading = false;
			return;
		}
		const token = (fetchToken += 1);
		loading = true;
		loadError = null;
		listActivities(clientId)
			.then((activities) => {
				if (token !== fetchToken) return;
				chains = buildHistory(activities);
				loading = false;
			})
			.catch((err) => {
				if (token !== fetchToken) return;
				loadError = err instanceof ApiError ? err.message : 'Could not load past notes.';
				loading = false;
			});
	});

	const STATUS_LABEL: Record<ActivityStatus, string> = {
		draft: 'Draft',
		signed: 'Signed',
		amended: 'Amended — superseded'
	};

	function toggle(headId: string) {
		expanded = { ...expanded, [headId]: !expanded[headId] };
	}
</script>

<div class="flex flex-col gap-2" data-testid="history">
	<div class="flex items-center justify-between">
		<span class="text-xs font-medium tracking-wide text-ink-muted uppercase">Activity history</span>
		{#if ui.selectedClientId}
			<div class="flex items-center gap-1">
				<button
					type="button"
					class="rounded px-1.5 py-1 text-xs text-ink-muted hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
					data-testid="history-mindmap"
					onclick={() => ui.openClientMindmap()}
				>
					Mindmap
				</button>
				<button
					type="button"
					class="rounded px-1.5 py-1 text-xs text-ink-muted hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
					data-testid="history-new-note"
					onclick={() => ui.selectActivity(null)}
				>
					New note
				</button>
			</div>
		{/if}
	</div>

	{#if !ui.selectedClientId}
		<div class="flex flex-col items-start gap-2 rounded-lg border border-dashed border-hairline p-4 text-sm text-ink-muted">
			<History class="h-4 w-4 text-ink-faint" aria-hidden="true" />
			<p>Select a client to see past notes.</p>
		</div>
	{:else if loading}
		<p class="px-1 text-sm text-ink-muted" data-testid="history-loading">Loading history…</p>
	{:else if loadError}
		<p class="rounded-lg border border-hairline bg-panel px-3 py-2 text-sm text-terracotta" data-testid="history-error">
			{loadError}
		</p>
	{:else if chains.length === 0}
		<div class="flex flex-col items-start gap-2 rounded-lg border border-dashed border-hairline p-4 text-sm text-ink-muted" data-testid="history-empty">
			<History class="h-4 w-4 text-ink-faint" aria-hidden="true" />
			<p>No past notes for this client yet.</p>
		</div>
	{:else}
		<ul class="flex flex-col gap-1" data-testid="history-list">
			{#each chains as chain (chain.head.id)}
				{@const head = chain.head}
				{@const selected = ui.selectedActivityId === head.id}
				<li>
					<button
						type="button"
						class="flex w-full items-center rounded-lg border px-3 py-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage
							{selected ? 'border-sage/40 bg-sage-soft' : 'border-transparent hover:border-hairline hover:bg-sage-soft/50'}"
						aria-current={selected}
						data-testid="history-row"
						data-status={head.status}
						onclick={() => ui.selectActivity(head.id)}
					>
						<span class="flex min-w-0 flex-col gap-0.5">
							<span class="truncate text-sm font-medium {selected ? 'text-sage-dark' : 'text-ink'}">
								{formatSessionDate(rowDate(head))}
							</span>
							<span class="flex items-center gap-1.5 text-xs text-ink-faint">
								{#if head.format}<span>{head.format}</span>{/if}
								<span class="flex items-center gap-0.5">
									{#if head.status === 'signed'}
										<Lock class="h-3 w-3" aria-hidden="true" />
									{:else}
										<Pencil class="h-3 w-3" aria-hidden="true" />
									{/if}
									{STATUS_LABEL[head.status]}
								</span>
							</span>
						</span>
					</button>

					{#if chain.priorVersions.length > 0}
						<button
							type="button"
							class="mt-0.5 ml-3 flex items-center gap-1 text-xs text-ink-faint hover:text-ink-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
							data-testid="history-disclosure"
							aria-expanded={expanded[head.id] ?? false}
							aria-controls={`history-group-${head.id}`}
							onclick={() => toggle(head.id)}
						>
							{#if expanded[head.id]}
								<ChevronDown class="h-3 w-3" aria-hidden="true" />
							{:else}
								<ChevronRight class="h-3 w-3" aria-hidden="true" />
							{/if}
							{chain.priorVersions.length} prior version{chain.priorVersions.length === 1 ? '' : 's'}
						</button>
						<div id={`history-group-${head.id}`}>
							{#if expanded[head.id]}
								<ul class="mt-0.5 ml-3 flex flex-col gap-0.5 border-l border-hairline pl-2">
									{#each chain.priorVersions as prior (prior.id)}
										{@const priorSelected = ui.selectedActivityId === prior.id}
										<li>
											<button
												type="button"
												class="flex w-full items-center justify-between gap-2 rounded px-2 py-1 text-left text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage
													{priorSelected ? 'bg-sage-soft text-sage-dark' : 'text-ink-muted hover:bg-sage-soft/50'}"
												aria-current={priorSelected}
												data-testid="history-row-prior"
												data-status={prior.status}
												onclick={() => ui.selectActivity(prior.id)}
											>
												<span class="truncate">{formatSessionDate(rowDate(prior))}</span>
												<span class="shrink-0 text-ink-faint">{STATUS_LABEL[prior.status]}</span>
											</button>
										</li>
									{/each}
								</ul>
							{/if}
						</div>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
</div>
