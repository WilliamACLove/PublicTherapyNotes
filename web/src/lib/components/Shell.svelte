<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	import { goto } from '$app/navigation';
	import { ui } from '$lib/stores/ui.svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import { Notebook, PanelLeft, ChevronLeft, X, Settings, LogOut, Info } from '@lucide/svelte';
	import ClientList from './ClientList.svelte';
	import ProfileEditor from './ProfileEditor.svelte';
	import CaptureForm from './CaptureForm.svelte';
	import HistoryList from './HistoryList.svelte';
	import OpenActivity from './OpenActivity.svelte';
	import Icd10Lookup from './Icd10Lookup.svelte';
	import ClientMindmap from './ClientMindmap.svelte';

	// Multi-user LAN deployment (sub-project A): clears the session cookie via
	// the api, then sends the browser to /login. The +layout.ts gate re-checks
	// /api/auth/me on the next navigation and keeps it there.
	async function logout() {
		await fetch('/api/auth/logout', { method: 'POST' });
		await goto('/login');
	}

	// Pane open/closed state lives on the `settings` store, not the `ui` store: it's
	// a durable layout PREFERENCE (persisted to localStorage alongside default format
	// / model / simple mode), not per-client working state that FR-CM-4 isolation
	// clears on a client switch. Both panes default OPEN — the profile pane hosts the
	// per-client session-material retention controls, and behind a collapsed pane they
	// were effectively undiscoverable — and the collapse persists, because a choice the
	// next reload undoes is not a choice. Simple mode (shared state on `ui`) still wins:
	// it hides both side panes regardless of their individual open/closed state.
	let showLeft = $derived(!ui.simpleMode && settings.clientPaneOpen);
	let showLeftRail = $derived(!ui.simpleMode && !settings.clientPaneOpen);
	let showRight = $derived(!ui.simpleMode && settings.profilePaneOpen);
	let showRightTab = $derived(!ui.simpleMode && !settings.profilePaneOpen);
</script>

<div class="flex h-dvh flex-col bg-paper text-ink">
	<!-- Top bar -->
	<header
		class="flex h-14 shrink-0 items-center justify-between border-b border-hairline px-4"
	>
		<div class="flex items-center gap-2">
			<Notebook class="h-5 w-5 text-sage" aria-hidden="true" />
			<span class="font-display text-lg font-medium tracking-tight">TherapyNotes</span>
		</div>

		<div class="flex items-center gap-1">
			<a
				href="/about"
				class="flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-ink-muted transition-colors hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="about-link"
			>
				<Info class="h-4 w-4" aria-hidden="true" />
				About
			</a>
			<!-- All non-happy-path controls (default format/model, Simple mode) live
			     on the Settings page, not here — this is just the door to it. -->
			<a
				href="/settings"
				class="flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-ink-muted transition-colors hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="settings-link"
			>
				<Settings class="h-4 w-4" aria-hidden="true" />
				Settings
			</a>
			<button
				type="button"
				onclick={logout}
				class="flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-ink-muted transition-colors hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="logout-button"
			>
				<LogOut class="h-4 w-4" aria-hidden="true" />
				Sign out
			</button>
		</div>
	</header>

	<!-- Body: left / center / right -->
	<div class="flex min-h-0 flex-1">
		{#if showLeft}
			<aside
				class="flex w-72 shrink-0 flex-col gap-6 overflow-y-auto border-r border-hairline bg-panel p-4"
				data-testid="pane-left"
			>
				<div class="flex items-center justify-between">
					<span class="text-xs font-medium tracking-wide text-ink-muted uppercase">Clients</span>
					<button
						type="button"
						class="rounded p-1 text-ink-faint hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
						aria-label="Collapse client panel"
						onclick={() => settings.setClientPaneOpen(false)}
					>
						<PanelLeft class="h-4 w-4" aria-hidden="true" />
					</button>
				</div>

				<ClientList />

				<HistoryList />

				<Icd10Lookup />
			</aside>
		{:else if showLeftRail}
			<div class="flex w-12 shrink-0 flex-col items-center border-r border-hairline bg-panel py-4">
				<button
					type="button"
					class="rounded p-1.5 text-ink-faint hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
					aria-label="Expand client panel"
					onclick={() => settings.setClientPaneOpen(true)}
				>
					<PanelLeft class="h-4 w-4" aria-hidden="true" />
				</button>
			</div>
		{/if}

		<!--
			Scroll container is `main` (a plain block, not a flex-center) so a note taller than
			the viewport scrolls fully. Centering lives on the inner `min-h-full` wrapper: it's
			at-least-full-height, so short content (empty state / compose form) is centered, but
			when the content is taller it grows and the top stays reachable. `items-center` +
			`overflow` on the scroll container itself would push the top above the scroll origin
			(unreachable) — the bug this structure fixes.
		-->
		<main class="min-w-0 flex-1 overflow-y-auto" data-testid="pane-center">
			<div class="flex min-h-full w-full items-center justify-center p-8">
				<div
					class={ui.selectedActivityId !== null || ui.showClientMindmap ? 'hidden' : 'flex w-full items-center justify-center'}
					data-testid="compose-pane"
				>
					<CaptureForm />
				</div>
				{#if ui.showClientMindmap && ui.selectedClientId}
					<ClientMindmap clientId={ui.selectedClientId} />
				{:else if ui.selectedActivityId}
					<OpenActivity activityId={ui.selectedActivityId} />
				{/if}
			</div>
		</main>

		{#if showRight}
			<aside class="flex w-80 shrink-0 flex-col gap-4 overflow-y-auto border-l border-hairline bg-panel p-4" data-testid="pane-right">
				<div class="flex items-center justify-between">
					<span class="text-xs font-medium tracking-wide text-ink-muted uppercase">Client profile</span>
					<button
						type="button"
						class="rounded p-1 text-ink-faint hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
						aria-label="Close profile panel"
						onclick={() => settings.setProfilePaneOpen(false)}
					>
						<X class="h-4 w-4" aria-hidden="true" />
					</button>
				</div>
				<ProfileEditor />
			</aside>
		{:else if showRightTab}
			<button
				type="button"
				class="flex w-6 shrink-0 flex-col items-center justify-center gap-1 border-l border-hairline bg-panel text-ink-faint hover:bg-sage-soft hover:text-sage focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sage"
				aria-label="Open profile panel"
				data-testid="right-pane-toggle"
				onclick={() => settings.setProfilePaneOpen(true)}
			>
				<ChevronLeft class="h-3.5 w-3.5" aria-hidden="true" />
				<span class="[writing-mode:vertical-rl] text-[11px] tracking-wide">Profile</span>
			</button>
		{/if}
	</div>
</div>
