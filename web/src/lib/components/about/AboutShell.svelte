<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import { DOCS } from './docs';

	let { initialSlug }: { initialSlug?: string } = $props();

	// svelte-ignore state_referenced_locally
	let selected = $state(DOCS.some((d) => d.slug === initialSlug) ? initialSlug! : DOCS[0].slug);
	let current = $derived(DOCS.find((d) => d.slug === selected) ?? DOCS[0]);
	const Doc = $derived(current.component);

	// Follow a changing initialSlug (e.g. a hash-only nav to /about#privacy from
	// elsewhere in /about, which does not remount this component) without
	// clobbering an explicit nav-button click: this effect depends only on
	// initialSlug, not on selected. A missing/invalid slug is a no-op — fail-safe.
	$effect(() => {
		if (initialSlug && DOCS.some((d) => d.slug === initialSlug)) selected = initialSlug;
	});
</script>

<div class="mx-auto flex w-full max-w-4xl gap-8 px-6 py-10">
	<nav class="flex w-52 shrink-0 flex-col gap-1" data-testid="about-nav" aria-label="About & Privacy">
		{#each DOCS as doc (doc.slug)}
			<button
				type="button"
				data-doc-slug={doc.slug}
				aria-current={selected === doc.slug}
				onclick={() => (selected = doc.slug)}
				class="rounded-md px-3 py-2 text-left text-sm font-medium transition-colors
					{selected === doc.slug
					? 'bg-sage-soft text-sage-dark'
					: 'text-ink-muted hover:bg-sage-soft/50 hover:text-ink'}"
			>
				{doc.title}
			</button>
		{/each}
	</nav>
	<div class="min-w-0 flex-1" data-testid="about-doc" data-doc-slug={selected}>
		<Doc />
	</div>
</div>
