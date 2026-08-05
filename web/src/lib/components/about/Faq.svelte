<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import DocLayout from './DocLayout.svelte';
	const QA = [
		{ q: 'Is my client data safe?',
			a: 'Your notes are drafted on equipment you control, and your raw notes never go to anyone else — unless you choose a cloud model, and even then only a de-identified version (no names) is sent.' },
		{ q: 'Where does my data go?',
			a: 'Nowhere, if you use a model on your own equipment. If you use a cloud model, only the de-identified note leaves your control; the real names stay with you.' },
		{ q: 'What changes if I use a cloud model?',
			a: 'The note is de-identified on your equipment first, and the de-identified version is sent to the AI provider you chose to draft. One honest caveat: that provider may keep a copy and use it for their own purposes, under their own privacy policy — so it’s worth reading it. Prefer that nothing leave? Use a model on your own equipment.' },
		{ q: 'Does the AI make things up?',
			a: 'It’s built not to. It organizes what you recorded and checks each statement against your notes; anything it can’t confirm is flagged for you rather than presented as fact. You review and sign.' },
		{ q: 'Can I trust the note?',
			a: 'Trust it the way you’d trust a draft you review: look at the flagged lines and the receipt, edit anything, then sign. You are the clinician of record.' },
		{ q: 'Who can see my notes?',
			a: 'Only you. If several therapists share the app, each sees only their own clients.' },
		{ q: 'Can I change a signed note?',
			a: 'A signed note is locked. To change it, you create an amendment — a new version — and the original stays part of the record.' },
		{ q: 'How do I get a note into my records?',
			a: 'Open a signed note and use Copy, then paste it into your practice’s system of record.' },
		{ q: 'What happens to a session recording?',
			a: 'It stays on equipment you control, always — the audio never goes to the cloud. The audio is kept only until you approve the transcript, then it is deleted. By default, the transcript is deleted too, when you sign the note — what remains is the note itself, plus any safety excerpts you acknowledged as part of it. That default isn’t a rule you’re stuck with: you can choose to keep the transcript instead, at any of three levels — see How your data is protected. A note built from a recording can never use a cloud model, whether or not you keep the transcript.' },
		{ q: 'I deleted a note’s source material. Why can I still see something about that session in the mindmap?',
			a: 'Because a mindmap node’s AI-suggested label, and a connection’s reasoning for why it linked two nodes, are the model’s own words about the session — a paraphrase, not a copy of it — so deleting the material they were drawn from doesn’t touch them. The verbatim quote is gone; the label and the reasoning stay. The one exception is a reinforcement’s reasoning, which is stored with its quote and is deleted along with it. A node only ever says its material has been deleted, not which act or when — open that note’s Source material panel for the exact answer.' }
	];
</script>

<DocLayout title="Frequently asked questions">
	{#each QA as item (item.q)}
		<div>
			<h2 class="font-display text-lg font-medium text-ink">{item.q}</h2>
			<p class="mt-1">{item.a}</p>
		</div>
	{/each}
</DocLayout>
