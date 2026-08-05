<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import DocLayout from './DocLayout.svelte';
	const TASKS = [
		{ t: 'Start a note', d: 'Pick a client, type or paste your session notes into the capture box, and choose a format. Generate when you’re ready — nothing happens until you do.' },
		{ t: 'Choose which model drafts my notes', d: 'In Settings, set your default model. You can also change it per note from the capture form. Cloud models are marked and de-identify every note first.' },
		{ t: 'Use a cloud model', d: 'Add the provider’s API key in Settings, then pick that model. The de-identification happens automatically before anything leaves your equipment.' },
		{ t: 'See what the AI was sent', d: 'On a draft, open “What the AI saw” to read the exact prompt and response — including, for a cloud model, the de-identified text that actually left.' },
		{ t: 'Check where each line came from', d: 'Open the trust receipt under a note to see the citation ledger and which statements were verified against your record.' },
		{ t: 'Sign or amend a note', d: 'Review the draft, resolve any flags, and Sign. To change a signed note, use Amend — it creates a new version and keeps the original.' },
		{ t: 'Copy a note into my records', d: 'Open a signed note and use Copy, then paste into your system of record.' },
		{ t: 'Turn on Simple mode', d: 'In Settings, toggle Simple mode for a quieter, single-note view that hides the side panels.' },
		{ t: 'Record a session', d: 'To record a session, select the client, then use Record session in the note composer. The first time, you’ll log the client’s consent (the consent language to read them is right there). When you stop, the session is transcribed on your own equipment — review the transcript, fix anything that was misheard, and approve it (approving deletes the audio). Then generate the note as usual; the transcript is included and, by default, deleted when you sign — choose to keep it instead in Settings, for one client, or for just this session (see How your data is protected).' }
	];
</script>

<DocLayout title="How do I…">
	{#each TASKS as item (item.t)}
		<div>
			<h2 class="font-display text-lg font-medium text-ink">{item.t}</h2>
			<p class="mt-1">{item.d}</p>
		</div>
	{/each}
</DocLayout>
