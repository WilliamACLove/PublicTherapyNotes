<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	let { title, children }: { title: string; children: import('svelte').Snippet } = $props();
</script>

<article class="flex flex-col gap-4">
	<h1 class="font-display text-2xl font-medium text-ink">{title}</h1>
	<div class="flex flex-col gap-4 text-[15px] leading-relaxed text-ink-muted [&_strong]:text-ink [&_em]:text-ink">
		{@render children()}
	</div>
</article>
