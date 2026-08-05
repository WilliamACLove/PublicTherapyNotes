<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * The per-note model choice — secondary to Generate by design (never competes
	 * with it). Seeds from `settings.defaultModel` (the workspace default) and
	 * overrides for THIS note only; `CaptureForm` re-seeds it on every client
	 * switch. Groups the discovered catalog local-vs-cloud so the privacy
	 * implication reads at a glance; a keyless cloud provider is shown DISABLED
	 * (discoverable, not hidden). Fail-soft: if discovery never loads, the store's
	 * `modelGroupsForDisplay` still guarantees the current model stays selectable.
	 * Hidden entirely in Simple mode by the caller.
	 */
	import { onMount } from 'svelte';
	import { settings } from '$lib/stores/settings.svelte';
	import { modelLabel } from '$lib/api/models';

	let {
		value = $bindable<string>(''),
		disabled = false,
		cloudDisabled = false
	}: { value?: string; disabled?: boolean; cloudDisabled?: boolean } = $props();

	onMount(() => {
		if (!settings.modelsLoaded) void settings.refreshModels();
	});

	function groupLabel(provider: string): string {
		if (provider === 'local') return 'Equipment you control';
		if (provider === 'current') return 'Current model';
		return 'Cloud — anonymized first';
	}
	function isCloud(provider: string): boolean {
		return provider !== 'local' && provider !== 'current';
	}
</script>

<label class="flex items-center gap-1.5 text-xs text-ink-faint" data-testid="model-picker">
	running on
	<select
		bind:value
		{disabled}
		class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted focus:outline-none focus:ring-2 focus:ring-sage disabled:opacity-60"
		data-testid="model-select"
	>
		{#each settings.modelGroupsForDisplay as group (group.provider)}
			{@const cloudLocked = cloudDisabled && isCloud(group.provider)}
			<optgroup
				label={groupLabel(group.provider) +
					(cloudLocked
						? ' — unavailable for recorded sessions'
						: group.available
							? ''
							: ' — add a key in Settings')}
			>
				{#each group.models as m (m.id)}
					<option
						value={m.id}
						disabled={!group.available || cloudLocked}
						data-testid="model-option-{m.id}"
					>
						{modelLabel(m)}{isCloud(group.provider) ? ' (cloud)' : ''}
					</option>
				{/each}
			</optgroup>
		{/each}
	</select>
</label>
