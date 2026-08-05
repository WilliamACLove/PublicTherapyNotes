<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	interface Step {
		lbl: string;
		title: string;
		body: string;
		control: string;
	}
	const STEPS: Step[] = [
		{
			lbl: 'Capture',
			title: 'You write it down',
			body: 'You jot down the session in your own words — as rough or as detailed as you like. This is your raw material, and nothing is generated until you decide to.',
			control:
				'Nothing happens automatically. You choose when — and whether — to turn your notes into a draft.'
		},
		{
			lbl: 'Draft',
			title: 'The AI organizes it',
			body: 'The app turns your notes into a structured clinical note (in your chosen format, like PIRP or SOAP). Its job is deliberately narrow: it organizes and phrases what <em>you</em> recorded — it does not add facts of its own.',
			control:
				'You pick the format, and which model drafts it. If you choose a cloud model, your note is de-identified first — see <a class="xlink" href="/about#privacy">How your data is protected</a>.'
		},
		{
			lbl: 'Check',
			title: 'Every statement is checked against your notes',
			body: 'The app compares each statement in the draft back to what you actually recorded, and marks anything it couldn’t confirm. This is how it keeps the note honest instead of letting the AI fill in gaps.',
			control:
				'Unconfirmed lines are flagged for you to look at — never shown as confirmed. Grey is not green: “still checking” never poses as “verified.”'
		},
		{
			lbl: 'Safety',
			title: 'It looks for safety content',
			body: 'The app scans the session for risk or safety-related content — for example, mentions of harm — and surfaces anything it finds, so it doesn’t slip past in a long note.',
			control:
				'You can’t sign until you’ve reviewed anything it flags. That’s a deliberate stop, not a gentle suggestion.'
		},
		{
			lbl: 'Sign',
			title: 'You review and sign',
			body: 'You read the note, edit anything you want, and sign it. Only then is it final.',
			control:
				'You are the clinician of record. The note is your work and your responsibility — the app never signs for you.'
		},
		{
			lbl: 'Amend',
			title: 'Changes are tracked, not hidden',
			body: 'A signed note is locked. If something needs to change, you create an amendment — a new version — and the original stays part of the record.',
			control:
				'Nothing is ever silently rewritten. The history of a note is preserved, the way a clinical record should be.'
		}
	];
	let i = $state(0);
	let s = $derived(STEPS[i]);
	function step(d: number) {
		i = Math.max(0, Math.min(STEPS.length - 1, i + d));
	}
</script>

<div class="wrap" data-testid="viz-lifecycle" data-step={i}>
	<h1>How a note comes together</h1>
	<p class="sub">
		From your rough notes to a signed clinical note — six steps, and what you're in control of at
		each one. Click any step.
	</p>

	<div class="steps">
		{#each STEPS as st, k (st.lbl)}
			<button
				class="stepbtn"
				class:on={k === i}
				class:done={k < i}
				data-testid={`lifecycle-step-${k}`}
				onclick={() => (i = k)}
			>
				<span class="num">{k + 1}</span>
				<span class="lbl">{st.lbl}</span>
			</button>
		{/each}
	</div>

	<div class="detail">
		<div class="d-eyebrow">Step {i + 1} of {STEPS.length}</div>
		<h2>{s.title}</h2>
		<div class="d-body">{@html s.body}</div>
		<div class="control">
			<span class="k-icon">✋</span>
			<div>
				<div class="k-label">You're in control</div>
				<div class="k-body">{@html s.control}</div>
			</div>
		</div>
		<div class="nav">
			<button class="btn" data-testid="lifecycle-back" disabled={i === 0} onclick={() => step(-1)}
				>‹ Back</button
			>
			<button
				class="btn primary"
				data-testid="lifecycle-next"
				disabled={i === STEPS.length - 1}
				onclick={() => step(1)}>Next ›</button
			>
			<span class="count">{i + 1} / {STEPS.length}</span>
		</div>
	</div>
</div>

<style>
	.wrap {
		max-width: 820px;
		margin: 0 auto;
	}
	h1 {
		font-family: var(--font-display);
		font-weight: 560;
		font-size: 28px;
		letter-spacing: -0.01em;
		margin: 0.35em 0 0.15em;
	}
	.sub {
		color: var(--color-ink-muted);
		font-size: 15px;
		margin: 0 0 26px;
		max-width: 64ch;
	}

	/* stepper rail */
	.steps {
		display: grid;
		grid-template-columns: repeat(6, 1fr);
		gap: 0;
		position: relative;
		margin-bottom: 8px;
	}
	.steps::before {
		content: '';
		position: absolute;
		top: 19px;
		left: 8%;
		right: 8%;
		height: 2px;
		background: var(--color-hairline);
		z-index: 0;
	}
	.stepbtn {
		position: relative;
		z-index: 1;
		background: none;
		border: 0;
		cursor: pointer;
		font-family: var(--font-sans);
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 7px;
		padding: 0 2px;
	}
	.stepbtn .num {
		width: 38px;
		height: 38px;
		border-radius: 50%;
		background: var(--color-panel);
		border: 2px solid var(--color-hairline);
		display: flex;
		align-items: center;
		justify-content: center;
		font-weight: 700;
		font-size: 15px;
		color: var(--color-ink-faint);
		transition: 0.2s;
	}
	.stepbtn .lbl {
		font-size: 12px;
		font-weight: 600;
		color: var(--color-ink-faint);
		text-align: center;
		transition: 0.2s;
		line-height: 1.25;
	}
	.stepbtn:hover .num {
		border-color: var(--color-sage);
		color: var(--color-sage);
	}
	.stepbtn.on .num {
		background: var(--color-sage);
		border-color: var(--color-sage);
		color: #fff;
		box-shadow: 0 0 0 4px var(--color-sage-soft);
	}
	.stepbtn.on .lbl {
		color: var(--color-sage-dark);
	}
	.stepbtn.done .num {
		border-color: var(--color-sage);
		color: var(--color-sage);
	}

	/* detail card */
	.detail {
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 16px;
		padding: 22px 22px;
		margin-top: 22px;
	}
	.detail .d-eyebrow {
		font-size: 11px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		font-weight: 700;
		color: var(--color-ink-faint);
	}
	.detail h2 {
		font-family: var(--font-display);
		font-weight: 560;
		font-size: 21px;
		margin: 0.25em 0 0.5em;
	}
	.detail .d-body {
		font-size: 14.5px;
		color: var(--color-ink-muted);
		line-height: 1.6;
		max-width: 66ch;
	}
	.control {
		display: flex;
		gap: 10px;
		align-items: flex-start;
		margin-top: 16px;
		background: var(--color-sage-soft);
		border: 1px solid #d6e2da;
		border-radius: 11px;
		padding: 12px 14px;
	}
	.control .k-icon {
		font-size: 15px;
		margin-top: 1px;
	}
	.control .k-label {
		font-size: 11px;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		font-weight: 700;
		color: var(--color-sage-dark);
	}
	.control .k-body {
		font-size: 14px;
		color: var(--color-ink);
		margin-top: 2px;
		line-height: 1.5;
	}
	.control .k-body :global(.xlink) {
		color: var(--color-sage);
		font-weight: 600;
		text-decoration: underline;
		text-underline-offset: 2px;
	}

	.nav {
		display: flex;
		gap: 12px;
		align-items: center;
		margin-top: 20px;
	}
	.btn {
		font-family: var(--font-sans);
		font-size: 14px;
		font-weight: 600;
		border: 1px solid var(--color-hairline);
		background: var(--color-panel);
		color: var(--color-ink-muted);
		border-radius: 9px;
		padding: 9px 16px;
		cursor: pointer;
		transition: 0.18s;
	}
	.btn:hover:not(:disabled) {
		border-color: var(--color-sage);
		color: var(--color-sage);
	}
	.btn.primary {
		background: var(--color-sage);
		color: #fff;
		border-color: var(--color-sage);
	}
	.btn.primary:hover:not(:disabled) {
		background: var(--color-sage-dark);
	}
	.btn:disabled {
		opacity: 0.4;
		cursor: default;
	}
	.count {
		margin-left: auto;
		font-size: 12px;
		color: var(--color-ink-faint);
	}
	@media (max-width: 640px) {
		.steps {
			grid-template-columns: repeat(3, 1fr);
			row-gap: 16px;
		}
		.steps::before {
			display: none;
		}
	}
</style>
