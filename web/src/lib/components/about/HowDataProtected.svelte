<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	import DocLayout from './DocLayout.svelte';
	import PrivacyDataFlow from './viz/PrivacyDataFlow.svelte';
	import DeidentifyDemo from './viz/DeidentifyDemo.svelte';
	import { getStatus } from '$lib/api/status';

	// Default OFF (no encryption claim) until the live status confirms otherwise —
	// fail-safe against a false green if the fetch is slow or fails.
	let encrypted = $state(false);
	$effect(() => {
		getStatus().then((s) => (encrypted = s.phiEncryptionAtRest));
	});
</script>

<DocLayout title="How your data is protected">
	<p>
		Your notes are drafted on <strong>equipment you control</strong> — your own computer, or one
		your practice runs. What that means for a note depends entirely on which model you choose to
		draft it. Here's exactly what leaves your control, and what never does.
	</p>

	<PrivacyDataFlow />

	<p>
		If you use a model on your own equipment, <strong>nothing goes to anyone else at
		all.</strong> If you use a cloud model, the note is de-identified first — names, dates of
		birth, contact details, addresses and ID numbers are replaced with placeholders before
		anything leaves your control, and you can open <strong>“What the AI saw”</strong> on any
		draft to read exactly what was sent. Here's what that looks like:
	</p>

	<DeidentifyDemo />

	<p data-testid="encryption-line">
		{#if encrypted}
			Only you can see your clients, and your notes are stored <strong>encrypted</strong> on
			equipment you control.
		{:else}
			Only you can see your clients, and your notes are stored on <strong>equipment you
			control</strong> — never handed to anyone else.
		{/if}
	</p>

	<p>
		You don't have to take our word for any of this. On any note drafted with a cloud model, the
		<span class="font-medium text-ink" data-testid="receipt-link">trust receipt</span>
		tells you how many identifiers were removed and where it went, and
		<span class="font-medium text-ink" data-testid="audit-link">“What the AI saw”</span>
		shows you the exact de-identified text that left — and that the names were restored here, on
		your own equipment.
	</p>

	<h2 class="font-display text-lg font-medium text-ink">Session recordings</h2>
	<p>
		If you choose to record a session, the recording is handled more strictly than anything else
		in this app — because it is your client's voice.
	</p>
	<ul class="flex list-disc flex-col gap-2 pl-5">
		<li>
			<strong>No recording without consent.</strong> Before the first recording, you log your
			client's consent — the app records <strong>your attestation</strong> (how consent was
			given, when, and which consent language you used). It is your professional log, not a
			client signature. The app refuses to record without it, every time, and you can revoke it
			at any time.
			<strong>One client at a time, for now:</strong> the consent record covers the client whose file you are in. If someone else takes part — a partner, a parent — the app has no way to log their consent yet, and the wording above is written for one person, so you would document their agreement your own way, outside the app.
		</li>
		<li>
			<strong>The audio never goes to the cloud.</strong> It is transcribed on equipment you
			control, by software running entirely in your practice. Notes built from a recording
			can't even use cloud models — <strong>cloud models are unavailable</strong> for them, by
			design, with no override.
		</li>
		<li>
			<strong>The audio is temporary.</strong> It is kept only so you can replay it while you
			check the transcript, and it is <strong>deleted the moment you approve</strong> the
			transcript. By default, the transcript is deleted too — when you sign the note (or delete
			the draft) — but that's a default, not a rule you can't change: you can choose to
			<strong>keep the transcript</strong> instead, at any of the three levels described below.
			What remains, when you don't keep it, is the finished note — and, if the recording
				contained safety-critical statements that became part of the note, the short excerpts
				you reviewed and acknowledged as its safety record.
		</li>
		<li>
			<strong>You correct the record.</strong> The transcript is editable before it is used —
			what the software misheard, you fix, and the note is built from your corrected version.
		</li>
	</ul>

	<h2 class="font-display text-lg font-medium text-ink">
		What happens to the material a note was written from
	</h2>
	<p>
		A note can be built from up to two kinds of material, and they are not the same thing, so the
		app treats them separately: <strong>My own notes</strong> — what you typed or dictated, your
		own professional account of the session — and <strong>Session transcripts</strong> —
		word-for-word, including what your client said. What you decide about one has no effect on
		the other.
	</p>
	<p>
		You control whether each is kept, at three levels, and the narrowest one you've set wins: a
		default for every client, an override for one client, and an override for a single session.
		Set nothing beyond the default, and it applies everywhere.
	</p>
	<p>
		<strong>Delete</strong> — on a signed note, or across a whole client's notes at once — removes
		the capture or recording itself, the draft it produced, any safety-check excerpts that weren't
		part of your note, and any mindmap quote that is no longer part of the signed note. Deleting
		either kind also removes any "over-called" feedback you gave on the excerpts that go with it —
		that feedback is stored on the excerpt itself, so it goes when the excerpt does. A statement
		you reported as <em>missed</em> is stored separately: deleting
		<strong>My own notes</strong> removes those too, while deleting
		<strong>Session transcripts</strong> alone leaves them in place. None of it can be undone.
	</p>
	<p>
		<strong>What "deleted" does not reach:</strong> if the AI suggested a label for a mindmap node,
		or explained why it thinks two nodes connect, that label and that explanation are the model's
		own words about your session — a paraphrase, not a copy of it — so they stay on your mindmap
		after the material they were drawn from is gone. "Deleted" means the verbatim material is
		gone, not that every trace of the session is. (A reinforcement's explanation is different: it
		is stored on the same row as its quote, so it is deleted with it.) A mindmap node only ever
		says that its material has been deleted — never which act or when; for the exact act and date,
		open that note's own Source material panel, described next.
	</p>
	<p>
		<strong>The one cost worth knowing before you turn off "My own notes":</strong> without your
		original capture, a later amendment to that note cannot be checked against what you originally wrote.
		The amendment still works — it is just unchecked, and the note says so. This applies to your
		own notes only; a transcript is never re-checked against a later amendment, kept or not.
	</p>
	<p>
		Every signed note has a <strong>Source material</strong> panel showing exactly what is still
		there for it, and why, when it isn't. A note signed before this panel existed says plainly that
		there is no record — kept and later deleted, or never captured — rather than guessing. Your
		client's profile shows the same thing rolled up across all of that client's notes, with a way
		to delete a kind of material everywhere at once.
	</p>
	<p>
		<strong>Archiving</strong> a client hides them from your working list and destroys nothing —
		every signed note stays exactly as it was, and you can bring the client back at any time.
		<strong>Signed notes can't be deleted at all</strong>, by design; only the material they were
		written from can be.
	</p>
</DocLayout>
