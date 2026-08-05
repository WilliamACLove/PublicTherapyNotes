<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Loads one activity selected from the history list and hands it to NoteView, which owns
	 * the rest of the lifecycle (read-only for signed/amended, resumable for a draft). Fetches
	 * fresh (getActivity) rather than trusting a possibly-stale list row. Amending follows the
	 * new draft (onAmended -> ui.selectActivity), keeping the open pane and history highlight
	 * in sync. A fetch token guards against a response for a note the clinician has left.
	 */
	import { Loader } from '@lucide/svelte';
	import { getActivity, type Activity } from '$lib/api/activities';
	import { ApiError } from '$lib/api/http';
	import { ui } from '$lib/stores/ui.svelte';
	import NoteView from './NoteView.svelte';

	let { activityId }: { activityId: string } = $props();

	let activity = $state<Activity | null>(null);
	let loading = $state(true);
	let hasError = $state(false);
	let loadError = $state<string | null>(null);
	let fetchToken = 0;

	$effect(() => {
		const id = activityId;
		const token = (fetchToken += 1);
		loading = true;
		hasError = false;
		loadError = null;
		activity = null;
		getActivity(id)
			.then((a) => {
				if (token !== fetchToken) return;
				activity = a;
				loading = false;
			})
			.catch((err) => {
				if (token !== fetchToken) return;
				hasError = true;
				loadError = err instanceof ApiError ? err.message : null;
				loading = false;
			});
	});
</script>

<div class="flex w-full max-w-[38rem] flex-col gap-6" data-testid="open-activity">
	{#if loading}
		<p class="flex items-center gap-2 text-sm text-ink-muted" data-testid="open-activity-loading">
			<Loader class="h-4 w-4 animate-spin" aria-hidden="true" />
			Opening note…
		</p>
	{:else if hasError}
		<p class="text-sm text-terracotta" data-testid="open-activity-error">
			Couldn't open this note.{#if loadError} {loadError}{/if}
		</p>
	{:else if activity}
		{#key activity.id}
			<NoteView
				activityId={activity.id}
				note={activity.final_content ?? activity.ai_draft ?? ''}
				generating={false}
				initialStatus={activity.status}
				cloudDisabled={activity.transcript_derived ?? false}
				onAmended={(newId) => ui.selectActivity(newId)}
			/>
		{/key}
	{/if}
</div>
