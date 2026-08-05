<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	interface Step {
		on: 'note' | 'fire' | 'cloud';
		pos: string;
		real: boolean;
		packet: string;
		title: string;
		body: string;
		leftValue: string | null;
	}

	const NOTE_REAL =
		'Client <span class="realname">Maria R.</span> described conflict with her son <span class="realname">Diego</span>…';
	const NOTE_DEID =
		'Client <span class="redacted">[PERSON_1]</span> described conflict with her son <span class="redacted">[PERSON_2]</span>…';
	const LEFT = '"…Client [PERSON_1] described conflict with her son [PERSON_2]…" — no names';

	const STEPS: Step[] = [
		{
			on: 'note',
			pos: '1%',
			real: true,
			packet: 'Maria R. — full session note',
			title: 'Your note, on equipment you control',
			body: 'You capture the session in your own words. Real names and details — everything stays on equipment you control for now.',
			leftValue: null
		},
		{
			on: 'fire',
			pos: '22%',
			real: false,
			packet: '[PERSON_1], [PERSON_2] — de-identified',
			title: 'The firewall removes the names first',
			body: 'Before anything can leave, the privacy firewall finds and replaces names, dates of birth, contact details, addresses and ID numbers with placeholders. This happens on your own equipment, before anything crosses to the AI provider you chose — and you can open "What the AI saw" to read exactly what was sent.',
			leftValue: null
		},
		{
			on: 'cloud',
			pos: '60%',
			real: false,
			packet: '[PERSON_1] — de-identified text',
			title: 'Only the de-identified version leaves your control',
			body: 'The de-identified text is sent to the AI provider you chose. The real names never leave your control.',
			leftValue: LEFT
		},
		{
			on: 'cloud',
			pos: '60%',
			real: false,
			packet: '[PERSON_1] — drafted note',
			title: 'The AI provider you chose drafts the note',
			body: 'Their model structures the de-identified text into a clinical note and sends it back — still with placeholders, never a real name.',
			leftValue: LEFT
		},
		{
			on: 'note',
			pos: '1%',
			real: true,
			packet: 'Maria R. — restored here',
			title: 'The names are restored — on your own equipment',
			body: 'Back on equipment you control, the placeholders become the real names again. The finished note is yours; the AI provider never saw who it was about.',
			leftValue: LEFT
		}
	];

	let mode = $state<'local' | 'cloud'>('cloud');
	let i = $state(0);
	function setMode(m: 'local' | 'cloud') {
		mode = m;
		if (m === 'cloud') i = 0;
	}
	function step(d: number) {
		i = Math.max(0, Math.min(STEPS.length - 1, i + d));
	}
	function goto(k: number) {
		i = k;
	}

	let s = $derived(STEPS[i]);
	let noteHtml = $derived(mode === 'local' ? NOTE_REAL : s.real ? NOTE_REAL : NOTE_DEID);
	// Readout text — honesty-critical: never contains a real name; only the placeholder.
	let readout = $derived(
		mode === 'local'
			? 'Nothing. It all stayed on equipment you control.'
			: s.leftValue
				? `Only this: ${s.leftValue}`
				: 'Nothing yet — it hasn’t crossed the edge of your control.'
	);
</script>

<div
	class="wrap"
	data-testid="viz-privacy-dataflow"
	data-mode={mode}
	data-step={mode === 'cloud' ? i : undefined}
>
	<h1>Where your note goes</h1>
	<p class="sub">
		Your notes are drafted on equipment you control — your own computer, or one your practice
		runs. A cloud model is different: it runs on the computers of the AI provider you chose. Here's exactly
		what leaves your control, and what never does. Switch between the two and step through it.
	</p>

	<div class="toggle" role="group" aria-label="Model type">
		<button
			data-testid="mode-local"
			aria-pressed={mode === 'local'}
			onclick={() => setMode('local')}>On your own equipment</button
		>
		<button
			data-testid="mode-cloud"
			aria-pressed={mode === 'cloud'}
			onclick={() => setMode('cloud')}>A cloud model</button
		>
	</div>

	<div class="stage">
		<div class="zones">
			<div>
				<div class="zone-label">🖥 Under your control</div>
				<div class="device">
					<span class="device-tag">Your equipment</span>
					<div class="node" class:on={s.on === 'note'}>
						<h4>Your session note</h4>
						<div class="note-line">{@html noteHtml}</div>
					</div>
					{#if mode === 'cloud'}
						<div class="node" class:on={s.on === 'fire'}>
							<h4><span class="shield">🛡</span> Privacy firewall</h4>
							<div class="note-line" style="font-size:13px;color:var(--color-ink-muted)">
								Removes names &amp; identifiers before anything can leave.
							</div>
						</div>
					{/if}
					{#if mode === 'local'}
						<div
							class="local-only note-line"
							style="font-size:13px;color:var(--color-ink-muted);margin-top:6px"
						>
							The note is drafted right here, on your own equipment. No firewall needed —
							nothing is leaving your control.
						</div>
					{/if}
				</div>
			</div>
			<div>
				<div class="zone-label">☁ The AI provider you chose</div>
				<div
					class="cloud"
					class:dim={mode === 'local'}
					class:active={mode === 'cloud' && s.on === 'cloud'}
				>
					<span class="cloud-tag">Their computers</span>
					<div class="cloud-icon">☁️</div>
					<div class="cloud-name">{mode === 'local' ? 'Not used' : 'Their model'}</div>
					<div class="cloud-note">
						{mode === 'local' ? 'No one else is involved' : 'Drafts from de-identified text only'}
					</div>
				</div>
			</div>
		</div>

		{#if mode === 'cloud'}
			<div class="rail">
				<div class="boundary"></div>
				<div class="boundary-tag">the edge of your control</div>
				<div class="packet" class:real={s.real} style="left:{s.pos}">
					<span class="lead">carrying</span><span>{s.packet}</span>
				</div>
			</div>
		{/if}

		<div class="caption">
			<div class="step-title">
				{mode === 'local' ? 'Nothing goes to anyone else' : s.title}
			</div>
			<div class="step-body">
				{mode === 'local'
					? 'The model runs on your own equipment — your computer, or one your practice controls. Your note, and the names in it, never leave your control.'
					: s.body}
			</div>
		</div>

		<div
			class="readout"
			data-testid="privacy-readout"
			class:nothing={mode === 'local' || !s.leftValue}
		>
			<span class="r-icon">{mode === 'local' || !s.leftValue ? '🔒' : '📤'}</span>
			<div>
				<div class="r-label">What has gone to the AI provider you chose</div>
				<div class="r-value"><code>{readout}</code></div>
			</div>
		</div>

		{#if mode === 'cloud'}
			<div class="controls">
				<button
					class="btn"
					data-testid="privacy-back"
					disabled={i === 0}
					onclick={() => step(-1)}>‹ Back</button
				>
				<button
					class="btn primary"
					data-testid="privacy-next"
					disabled={i === STEPS.length - 1}
					onclick={() => step(1)}>Next ›</button
				>
				<div class="dots">
					{#each STEPS as _, k (k)}
						<button
							type="button"
							class="dot"
							class:on={k === i}
							aria-label={`Go to step ${k + 1}`}
							onclick={() => goto(k)}
						></button>
					{/each}
				</div>
			</div>
		{/if}
	</div>

	{#if mode === 'cloud'}
		<div class="caveat" data-testid="privacy-caveat">
			<span class="c-icon">💡</span>
			<div>
				<div class="c-title">One honest thing about cloud models</div>
				<div class="c-body">
					Taking the names out protects <em>who</em> the note is about. But the de-identified note
					still goes to the AI provider you chose — and like any service you send information to, they
					may keep a copy and use it for their own purposes, such as helping improve their AI.
					What they're allowed to do with it is set by that company's own privacy policy, not by
					us. So before using a cloud model, it's worth reading that provider's privacy policy — so
					you know what happens to what you send, and what comes back. Prefer that nothing leave at
					all? Choose a model on your own equipment.
				</div>
			</div>
		</div>
	{/if}

	<p class="proof">
		You don't have to take our word for any of this. When a note is drafted with a cloud model,
		the <strong>receipt</strong> tells you how many identifiers were removed and where it went, and
		<strong>“What the AI saw”</strong> shows you the exact de-identified text that left — and proves
		the names were put back here, on your own equipment.
	</p>
</div>

<style>
	.wrap {
		max-width: 860px;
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
		margin: 0 0 22px;
		max-width: 64ch;
	}

	/* mode toggle */
	.toggle {
		display: inline-flex;
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 999px;
		padding: 4px;
		gap: 2px;
		margin-bottom: 22px;
	}
	.toggle button {
		font-family: var(--font-sans);
		font-size: 14px;
		font-weight: 600;
		border: 0;
		cursor: pointer;
		background: transparent;
		color: var(--color-ink-faint);
		padding: 8px 18px;
		border-radius: 999px;
		transition: 0.18s;
	}
	.toggle button[aria-pressed='true'] {
		background: var(--color-sage-soft);
		color: var(--color-sage-dark);
	}
	.toggle button:hover:not([aria-pressed='true']) {
		color: var(--color-ink-muted);
	}

	/* stage */
	.stage {
		position: relative;
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 18px;
		padding: 26px 24px 22px;
		overflow: hidden;
	}
	.zones {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 0;
		position: relative;
	}
	.zone-label {
		font-size: 11px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		font-weight: 700;
		color: var(--color-ink-faint);
		margin-bottom: 10px;
		display: flex;
		align-items: center;
		gap: 6px;
	}

	.device {
		border: 2px dashed var(--color-sage);
		border-radius: 14px;
		background: #fbfaf5;
		padding: 16px 14px;
		min-height: 200px;
		position: relative;
		transition: 0.25s;
	}
	.device .device-tag {
		position: absolute;
		top: -11px;
		left: 14px;
		background: var(--color-panel);
		padding: 0 8px;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		color: var(--color-sage-dark);
	}
	.cloud {
		border: 2px dashed var(--color-hairline);
		border-radius: 14px;
		background: var(--color-panel);
		padding: 16px 14px;
		min-height: 200px;
		margin-left: 26px;
		position: relative;
		transition: 0.25s;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		text-align: center;
	}
	.cloud .cloud-tag {
		position: absolute;
		top: -11px;
		left: 14px;
		background: var(--color-panel);
		padding: 0 8px;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		color: var(--color-ink-faint);
	}
	.cloud.dim {
		opacity: 0.45;
		filter: grayscale(0.4);
	}
	.cloud.active {
		border-color: var(--color-sage);
	}
	.cloud-icon {
		font-size: 30px;
		line-height: 1;
	}
	.cloud-name {
		font-weight: 600;
		margin-top: 6px;
		color: var(--color-ink-muted);
		font-size: 14px;
	}
	.cloud-note {
		font-size: 12px;
		color: var(--color-ink-faint);
		margin-top: 4px;
	}

	/* nodes inside device */
	.node {
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 11px;
		padding: 11px 12px;
		margin-bottom: 12px;
		transition: 0.22s;
	}
	.node.on {
		border-color: var(--color-sage);
		box-shadow: 0 0 0 3px var(--color-sage-soft);
	}
	.node h4 {
		margin: 0 0 5px;
		font-size: 12px;
		letter-spacing: 0.03em;
		text-transform: uppercase;
		color: var(--color-ink-faint);
		font-weight: 700;
		display: flex;
		align-items: center;
		gap: 6px;
	}
	.note-line {
		font-size: 14px;
		color: var(--color-ink);
	}
	.note-line :global(.redacted) {
		background: var(--color-sage-soft);
		color: var(--color-sage-dark);
		border-radius: 4px;
		padding: 0 5px;
		font-weight: 600;
	}
	.note-line :global(.realname) {
		background: var(--color-terracotta-soft);
		color: var(--color-terracotta);
		border-radius: 4px;
		padding: 0 5px;
		font-weight: 600;
	}
	.shield {
		font-size: 15px;
	}

	/* boundary line + travelling packet rail */
	.rail {
		position: relative;
		height: 56px;
		margin: 6px 0 2px;
	}
	.boundary {
		position: absolute;
		top: -14px;
		bottom: -232px;
		left: calc(50% + 4px);
		width: 0;
		border-left: 2px dashed var(--color-sage);
		opacity: 0.5;
	}
	.boundary-tag {
		position: absolute;
		left: calc(50% + 10px);
		top: -2px;
		font-size: 10.5px;
		color: var(--color-sage-dark);
		font-weight: 600;
		background: var(--color-panel);
		padding: 0 4px;
	}
	.packet {
		position: absolute;
		top: 12px;
		left: 1%;
		background: var(--color-sage);
		color: #fff;
		border-radius: 9px;
		padding: 7px 12px;
		font-size: 12.5px;
		font-weight: 600;
		white-space: nowrap;
		box-shadow: 0 4px 12px rgba(63, 98, 89, 0.28);
		transition:
			left 0.7s cubic-bezier(0.4, 0, 0.2, 1),
			background 0.3s;
	}
	.packet.real {
		background: var(--color-terracotta);
		box-shadow: 0 4px 12px rgba(181, 101, 74, 0.28);
	}
	.packet .lead {
		opacity: 0.8;
		font-weight: 500;
		font-size: 11px;
		margin-right: 5px;
	}

	/* caption + readout */
	.caption {
		margin-top: 18px;
		min-height: 44px;
	}
	.caption .step-title {
		font-family: var(--font-display);
		font-size: 18px;
		font-weight: 560;
	}
	.caption .step-body {
		color: var(--color-ink-muted);
		font-size: 14px;
		margin-top: 2px;
		max-width: 64ch;
	}

	.readout {
		display: flex;
		align-items: flex-start;
		gap: 10px;
		margin-top: 16px;
		background: var(--color-sage-soft);
		border: 1px solid #d6e2da;
		border-radius: 12px;
		padding: 12px 14px;
	}
	.readout.nothing {
		background: var(--color-paper);
		border-color: var(--color-hairline);
	}
	.readout .r-icon {
		font-size: 16px;
		margin-top: 1px;
	}
	.readout .r-label {
		font-size: 11px;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		font-weight: 700;
		color: var(--color-sage-dark);
	}
	.readout.nothing .r-label {
		color: var(--color-ink-faint);
	}
	.readout .r-value {
		font-size: 14px;
		color: var(--color-ink);
		margin-top: 2px;
	}
	.readout :global(code) {
		font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
		font-size: 13px;
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 5px;
		padding: 1px 6px;
	}

	/* controls */
	.controls {
		display: flex;
		align-items: center;
		gap: 12px;
		margin-top: 20px;
	}
	.controls .btn {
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
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.controls .btn:hover:not(:disabled) {
		border-color: var(--color-sage);
		color: var(--color-sage);
	}
	.controls .btn.primary {
		background: var(--color-sage);
		color: #fff;
		border-color: var(--color-sage);
	}
	.controls .btn.primary:hover:not(:disabled) {
		background: var(--color-sage-dark);
	}
	.controls .btn:disabled {
		opacity: 0.4;
		cursor: default;
	}
	.dots {
		display: flex;
		gap: 7px;
		margin-left: auto;
	}
	.dot {
		width: 8px;
		height: 8px;
		padding: 0;
		border: 0;
		border-radius: 50%;
		background: var(--color-hairline);
		transition: 0.2s;
		cursor: pointer;
	}
	.dot.on {
		background: var(--color-sage);
		transform: scale(1.25);
	}

	.proof {
		margin-top: 26px;
		font-size: 13px;
		color: var(--color-ink-muted);
		border-top: 1px solid var(--color-hairline);
		padding-top: 16px;
	}
	.proof :global(strong) {
		color: var(--color-ink);
	}

	/* honest caveat — ochre "be aware, not alarmed" tone; cloud mode only */
	.caveat {
		display: flex;
		gap: 11px;
		margin-top: 18px;
		background: var(--color-ochre-soft);
		border: 1px solid #e3d3a3;
		border-radius: 12px;
		padding: 13px 15px;
	}
	.caveat .c-icon {
		font-size: 15px;
		margin-top: 1px;
	}
	.caveat .c-title {
		font-weight: 700;
		font-size: 13px;
		color: var(--color-ochre);
		margin-bottom: 3px;
	}
	.caveat .c-body {
		font-size: 13.5px;
		color: var(--color-ink-muted);
		line-height: 1.55;
	}

	@media (max-width: 640px) {
		.zones {
			grid-template-columns: 1fr;
		}
		.cloud {
			margin-left: 0;
			margin-top: 16px;
		}
		.boundary {
			display: none;
		}
		.packet {
			position: static;
			transform: none;
			display: inline-block;
			margin-top: 8px;
		}
	}
</style>
