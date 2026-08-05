<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Deliberately secondary: note format is a workspace-level default
	 * (PIRP) that a clinician rarely needs to touch, so this renders as a
	 * small segmented control rather than a prominent dropdown — it should
	 * never compete with the Generate button for attention.
	 *
	 * Only `NOTE_FORMATS` (the formats M1a exposes in the UI — see
	 * `EXPOSED_FORMATS` in `generation/formats.py`) are offered; the
	 * backend defines several more for later milestones.
	 */
	import { NOTE_FORMATS, type NoteFormat } from '$lib/api/activities';

	let {
		value = $bindable<NoteFormat>('PIRP'),
		disabled = false
	}: { value: NoteFormat; disabled?: boolean } = $props();
</script>

<div class="flex items-center gap-2" data-testid="format-picker">
	<span class="text-xs text-ink-faint">Format</span>
	<div class="flex rounded-full border border-hairline bg-panel p-0.5">
		{#each NOTE_FORMATS as format (format)}
			<button
				type="button"
				{disabled}
				aria-pressed={value === format}
				data-testid="format-option-{format}"
				class="rounded-full px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-60
					{value === format ? 'bg-sage-soft text-sage-dark' : 'text-ink-faint hover:text-ink-muted'}"
				onclick={() => (value = format)}
			>
				{format}
			</button>
		{/each}
	</div>
</div>
