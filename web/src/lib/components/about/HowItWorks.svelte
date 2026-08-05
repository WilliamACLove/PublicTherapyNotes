<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import DocLayout from './DocLayout.svelte';
	import LifecycleStepper from './viz/LifecycleStepper.svelte';
</script>

<div data-testid="how-it-works-doc">
	<DocLayout title="How it works">
		<p>
			A note goes from your rough words to a signed clinical note in a handful of steps — and at
			every one, you're the one in control. Here's the whole flow.
		</p>

		<LifecycleStepper />

		<p>
			The most important thing to know: the AI's job is deliberately narrow. It organizes and
			phrases what <strong>you</strong> recorded — <strong>it does not add facts of its own.</strong>
			Anything it can't tie back to your notes is flagged for you to check, and a note is only
			ever final when <strong>you</strong> sign it.
		</p>
		<p>
			Want to see this for yourself? On any draft, open
			<span class="font-medium text-ink" data-testid="audit-mention">“What the AI saw”</span>
			to read exactly what was sent to the model and what came back, and the trust receipt to see
			where each line of the note came from.
		</p>
	</DocLayout>
</div>
