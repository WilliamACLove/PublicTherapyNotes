<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import { page } from '$app/state';
	import { ArrowLeft } from '@lucide/svelte';
	import AboutShell from '$lib/components/about/AboutShell.svelte';

	// Deep-link: /about#privacy opens that doc. Reactive (not read-once): a
	// hash-only navigation (e.g. a link from inside an About doc, like
	// /about -> /about#privacy) does not remount this page, so this must be
	// $derived to pick up the new hash (hash string, no leading '#').
	let initialSlug = $derived(page.url.hash ? page.url.hash.slice(1) : undefined);
</script>

<svelte:head><title>About & Privacy — TherapyNotes</title></svelte:head>

<div class="min-h-dvh bg-paper text-ink">
	<div class="mx-auto max-w-4xl px-6 pt-8">
		<a
			href="/"
			class="flex w-fit items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-ink-muted transition-colors hover:bg-sage-soft hover:text-sage"
			data-testid="back-to-workspace"
		>
			<ArrowLeft class="h-4 w-4" aria-hidden="true" />
			Back to workspace
		</a>
	</div>
	<AboutShell {initialSlug} />
</div>
