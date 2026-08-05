<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import { onDestroy } from 'svelte';
	import { Copy, Check, TriangleAlert, ChevronRight } from '@lucide/svelte';
	import { ICD10_SOURCE, searchIcd10 } from '$lib/icd10-codes';

	const LIMIT = 50;
	let open = $state(false);
	let query = $state('');
	let results = $derived(searchIcd10(query, LIMIT));
	let copiedCode = $state<string | null>(null);
	let errorCode = $state<string | null>(null);
	let copyTimer: ReturnType<typeof setTimeout> | undefined;

	onDestroy(() => clearTimeout(copyTimer));

	async function copy(code: string) {
		try {
			if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(code);
			else throw new Error('clipboard unavailable');
			errorCode = null;
			copiedCode = code;
			clearTimeout(copyTimer);
			copyTimer = setTimeout(() => (copiedCode = null), 1500);
		} catch {
			copiedCode = null;
			errorCode = code;
		}
	}
	function copyState(code: string): 'idle' | 'copied' | 'error' {
		return copiedCode === code ? 'copied' : errorCode === code ? 'error' : 'idle';
	}
</script>

<section class="flex flex-col gap-2" data-testid="icd10-lookup" data-open={open}>
	<button
		type="button"
		class="flex items-center gap-1.5 text-xs font-medium tracking-wide text-ink-muted uppercase hover:text-ink"
		data-testid="icd10-toggle"
		aria-expanded={open}
		aria-controls="icd10-panel"
		onclick={() => (open = !open)}
	>
		<ChevronRight class="h-3.5 w-3.5 transition-transform {open ? 'rotate-90' : ''}" aria-hidden="true" />
		Diagnosis codes
	</button>

	<div id="icd10-panel" class="flex flex-col gap-2">
		{#if open}
			<p class="text-[11px] leading-snug text-ink-faint" data-testid="icd10-caveat">
				Common mental-health codes — a curated ICD-10-CM subset, not the full set. Verify before clinical use.
			</p>

			<input
				type="text"
				bind:value={query}
				placeholder="Search ICD-10 (e.g. anxiety, F41)…"
				data-testid="icd10-search"
				class="rounded-md border border-hairline bg-paper px-2 py-1.5 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-sage"
			/>

			{#if !query.trim()}
				<p class="text-xs text-ink-faint">Type to search ICD-10 diagnosis codes.</p>
			{:else if results.length === 0}
				<p class="text-xs text-ink-faint">No match in this common-code set — check your billing system for the full ICD-10-CM.</p>
			{:else}
				<ul class="flex flex-col gap-1">
					{#each results as c (c.code)}
						<li class="flex items-start justify-between gap-2 rounded-md px-2 py-1.5 hover:bg-sage-soft/50">
							<span class="min-w-0">
								<span class="font-mono text-xs font-semibold text-sage-dark">{c.code}</span>
								<span class="block text-xs text-ink-muted">{c.description}</span>
							</span>
							<button
								type="button"
								class="shrink-0 rounded p-1 {copyState(c.code) === 'copied'
									? 'text-sage'
									: copyState(c.code) === 'error'
										? 'text-terracotta'
										: 'text-ink-faint hover:text-sage'}"
								data-testid="icd10-copy"
								data-copy-state={copyState(c.code)}
								aria-label={`Copy ${c.code}`}
								title={copyState(c.code) === 'error' ? "Couldn't copy" : `Copy ${c.code}`}
								onclick={() => copy(c.code)}
							>
								{#if copyState(c.code) === 'copied'}
									<Check class="h-3.5 w-3.5" aria-hidden="true" />
								{:else if copyState(c.code) === 'error'}
									<TriangleAlert class="h-3.5 w-3.5" aria-hidden="true" />
								{:else}
									<Copy class="h-3.5 w-3.5" aria-hidden="true" />
								{/if}
							</button>
						</li>
					{/each}
				</ul>
				{#if results.length >= LIMIT}
					<p class="text-xs text-ink-faint">Showing the first {LIMIT} — keep typing to narrow.</p>
				{/if}
			{/if}

			<p class="mt-1 border-t border-hairline pt-2 text-[11px] leading-snug text-ink-faint" data-testid="icd10-provenance">
				{ICD10_SOURCE.codeSet} ({ICD10_SOURCE.edition}) · verified {ICD10_SOURCE.compiledOn} via {ICD10_SOURCE.verifiedVia}<br />
				{ICD10_SOURCE.updateSchedule}
				<a href={ICD10_SOURCE.sourceUrl} target="_blank" rel="noopener noreferrer" class="underline hover:text-sage">{ICD10_SOURCE.maintainer}</a>
			</p>
		{/if}
	</div>
</section>
