<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	import { listClients, createClient, type Client } from '$lib/api/client';
	import { ApiError } from '$lib/api/http';
	import { ui } from '$lib/stores/ui.svelte';
	import { Plus, UserPlus, Loader } from '@lucide/svelte';

	let clients = $state<Client[]>([]);
	let loading = $state(true);
	let loadError = $state<string | null>(null);

	// Archived clients are hidden from the working list by default (matches
	// `owned_clients_stmt`'s server-side default) — this toggle re-fetches with the flag on,
	// rather than filtering a client-side cache, so the list always reflects what the server
	// currently reports.
	let showArchived = $state(false);

	// How many clients the toggle would reveal. Without it, "Show archived" gives her no signal
	// that anything is archived at all — she has to click to find out, and a therapist who
	// archived a client months ago has no way to know the list is incomplete (round-3 review,
	// Minor 6). Derived from the DIFFERENCE between two server answers rather than by filtering
	// `archived_at` in the browser: which clients count as archived stays the server's rule, the
	// same way the visible list does. `null` until both answers are in — an unknown count shows
	// no number rather than a placeholder zero.
	let archivedCount = $state<number | null>(null);

	let creating = $state(false);
	let newIdentifier = $state('');
	let newName = $state('');
	let createBusy = $state(false);
	let createError = $state<string | null>(null);

	// The LIST is the primary request; the badge count is a second, subordinate one. Awaiting both
	// together (`Promise.all`) made a failure of the count-only call blank the whole client list —
	// a dependency the default view never had (round-4 review, R4). The list now resolves and
	// renders on its own; if the count's request fails, the count is simply absent.
	async function fetchClients(includeArchived: boolean) {
		loading = true;
		loadError = null;
		let primary: Client[];
		try {
			primary = await listClients(includeArchived);
		} catch (err) {
			loadError = describeError(err, 'Could not load clients.');
			archivedCount = null;
			loading = false;
			return;
		}
		clients = primary;
		loading = false;

		// Still a server answer minus a server answer — never an `archived_at` filter applied in
		// the browser — but the OTHER half is all that's left to fetch, and it can fail alone.
		try {
			const other = await listClients(!includeArchived);
			const active = includeArchived ? other : primary;
			const all = includeArchived ? primary : other;
			archivedCount = all.length - active.length;
		} catch {
			archivedCount = null;
		}
	}

	// Re-fetches on mount, on the "Show archived" toggle, AND whenever `ui.clientsRevision`
	// ticks (a client was archived or brought back elsewhere, e.g. ProfileEditor) — mirrors
	// HistoryList's `ui.notesRevision` effect. Without the revision dependency, the archive
	// dialog's "hides this client from your client list" claim would be false: the just-archived
	// client would keep sitting in this default view until the next unrelated re-fetch.
	$effect(() => {
		void ui.clientsRevision;
		void fetchClients(showArchived);
	});

	function toggleShowArchived() {
		showArchived = !showArchived;
	}

	function describeError(err: unknown, fallback: string): string {
		return err instanceof ApiError ? err.message : fallback;
	}

	function displayName(c: Client): string {
		return c.name.trim() || c.identifier;
	}

	function openCreateForm() {
		creating = true;
		createError = null;
	}

	function cancelCreateForm() {
		creating = false;
		createError = null;
		newIdentifier = '';
		newName = '';
	}

	async function submitCreate(event: SubmitEvent) {
		event.preventDefault();
		const identifier = newIdentifier.trim();
		if (!identifier) {
			createError = 'A client ID is required.';
			return;
		}

		createBusy = true;
		createError = null;
		try {
			const name = newName.trim();
			const client = await createClient(name ? { identifier, name } : { identifier });
			clients = [...clients, client];
			ui.selectClient(client.id);
			cancelCreateForm();
		} catch (err) {
			createError = describeError(err, 'Could not create that client.');
		} finally {
			createBusy = false;
		}
	}
</script>

<div class="flex flex-col gap-3">
	<button
		type="button"
		class="self-start text-xs font-medium text-ink-faint hover:text-sage"
		data-testid="show-archived"
		onclick={toggleShowArchived}
	>
		{showArchived
			? 'Hide archived'
			: archivedCount === null
				? 'Show archived'
				: `Show archived (${archivedCount})`}
	</button>

	{#if loading}
		<p class="px-1 text-sm text-ink-muted">Loading clients…</p>
	{:else if loadError}
		<p class="rounded-lg border border-hairline bg-panel px-3 py-2 text-sm text-terracotta">
			{loadError}
		</p>
	{:else if clients.length === 0 && !creating}
		<div class="flex flex-col items-start gap-2 rounded-lg border border-dashed border-hairline p-4 text-sm text-ink-muted">
			<UserPlus class="h-4 w-4 text-ink-faint" aria-hidden="true" />
			<p>No clients yet. Add your first client to get started.</p>
		</div>
	{:else}
		<ul class="flex flex-col gap-1" data-testid="client-list">
			{#each clients as c (c.id)}
				{@const selected = ui.selectedClientId === c.id}
				<li>
					<button
						type="button"
						class="flex w-full flex-col items-start gap-0.5 rounded-lg border px-3 py-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage
							{selected
							? 'border-sage/40 bg-sage-soft'
							: 'border-transparent hover:border-hairline hover:bg-sage-soft/50'}"
						aria-current={selected}
						data-testid="client-list-item"
						onclick={() => ui.selectClient(c.id)}
					>
						<span class="flex w-full items-center gap-1.5">
							<span class="truncate text-sm font-medium {selected ? 'text-sage-dark' : 'text-ink'}">
								{displayName(c)}
							</span>
							{#if c.archived_at}
								<span
									class="shrink-0 rounded-full border border-hairline px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ink-faint uppercase"
									data-testid="archived-marker"
								>
									Archived
								</span>
							{/if}
						</span>
						<span class="truncate text-xs text-ink-faint">{c.identifier}</span>
					</button>
				</li>
			{/each}
		</ul>
	{/if}

	{#if creating}
		<form
			class="flex flex-col gap-2 rounded-lg border border-hairline bg-paper p-3"
			onsubmit={submitCreate}
		>
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Client ID
				<input
					type="text"
					required
					bind:value={newIdentifier}
					placeholder="e.g. a chart number or code"
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-sage"
					data-testid="new-client-identifier"
				/>
			</label>
			<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
				Name <span class="font-normal text-ink-faint">(optional)</span>
				<input
					type="text"
					bind:value={newName}
					placeholder="Client's name"
					class="rounded border border-hairline bg-panel px-2 py-1.5 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-sage"
					data-testid="new-client-name"
				/>
			</label>
			{#if createError}
				<!-- Inline field error tier (compact, no border) — mirrors CaptureForm's
				     genError. Block-level load errors (loadError above) use the bordered
				     box instead; the two tiers are deliberate, not drift. -->
				<p class="text-xs text-terracotta">{createError}</p>
			{/if}
			<div class="mt-1 flex gap-2">
				<button
					type="submit"
					disabled={createBusy}
					class="flex items-center gap-1.5 rounded-md bg-sage px-3 py-1.5 text-xs font-medium text-panel transition-colors hover:bg-sage-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage disabled:opacity-60"
					data-testid="create-client-submit"
				>
					{#if createBusy}
						<Loader class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
					{/if}
					Add client
				</button>
				<button
					type="button"
					onclick={cancelCreateForm}
					class="rounded-md px-3 py-1.5 text-xs font-medium text-ink-muted hover:bg-sage-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
				>
					Cancel
				</button>
			</div>
		</form>
	{:else}
		<button
			type="button"
			onclick={openCreateForm}
			class="flex items-center justify-center gap-1.5 rounded-lg border border-dashed border-hairline py-2 text-sm text-ink-muted transition-colors hover:border-sage hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
			data-testid="new-client-button"
		>
			<Plus class="h-4 w-4" aria-hidden="true" />
			New client
		</button>
	{/if}
</div>
