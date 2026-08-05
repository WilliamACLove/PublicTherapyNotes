<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	const TOKENS = [
		{ real: 'Maria R.', ph: '[PERSON_1]' },
		{ real: 'Diego', ph: '[PERSON_2]' },
		{ real: 'June 3rd', ph: '[DATE_1]' },
		{ real: 'Riverside Elementary', ph: '[ORG_1]' },
		{ real: 'Ashford', ph: '[LOCATION_1]' }
	];
	const noteFor = (real: boolean) => {
		const t = (k: number) =>
			`<span class="tok ${real ? 'real' : 'ph'}">${real ? TOKENS[k].real : TOKENS[k].ph}</span>`;
		return (
			`${t(0)} returned for her third session. ` +
			`She described ongoing conflict with her son ${t(1)}, ` +
			`and a difficult call with her ex-husband on ${t(2)}. ` +
			`She works at ${t(3)} and lives in ${t(4)}.`
		);
	};
	let view = $state<'you' | 'cloud'>('you');
	let noteHtml = $derived(noteFor(view === 'you'));
	let count = $derived(`${TOKENS.length} identifiers removed before anything left your equipment.`);
</script>

<div class="wrap" data-testid="viz-deidentify" data-view={view}>
	<h1>What de-identification does</h1>
	<p class="sub">
		When you use a cloud model, the note is de-identified before it leaves your equipment. Flip
		between what you see and what the cloud model would see.
	</p>

	<div class="toggle" role="group" aria-label="View">
		<button
			data-testid="deid-you"
			aria-pressed={view === 'you'}
			onclick={() => (view = 'you')}>What you see</button
		>
		<button
			data-testid="deid-cloud"
			aria-pressed={view === 'cloud'}
			onclick={() => (view = 'cloud')}>What the cloud model sees</button
		>
	</div>

	<div class="card">
		<div class="c-head">
			<span class="c-tag">Session note</span>
			<span class="badge" class:you={view === 'you'} class:cloud={view === 'cloud'}
				>{view === 'cloud' ? 'De-identified — safe to send' : 'On your equipment'}</span
			>
		</div>
		<div class="note" data-testid="deid-note">{@html noteHtml}</div>

		{#if view === 'you'}
			<div class="line neutral">
				<span class="l-icon">🔒</span>
				<div>
					This is your note, exactly as you wrote it. Nothing here leaves your equipment unless
					you choose a cloud model.
				</div>
			</div>
		{:else}
			<div class="line safe">
				<span class="l-icon">📤</span>
				<div>
					<strong>This — and only this — is what would be sent.</strong> Every name and identifying
					detail has been replaced with a placeholder. The real details stay on your equipment.
				</div>
			</div>
		{/if}

		{#if view === 'cloud'}
			<div class="legend" data-testid="deid-legend">
				<div class="leg-head">What was replaced</div>
				<div class="leg-grid">
					{#each TOKENS as t (t.real)}
						<div class="leg-row">
							<span class="r">{t.real}</span><span class="arrow">→</span><span class="p">{t.ph}</span
							>
						</div>
					{/each}
				</div>
				<div class="count">{count}</div>
			</div>
		{/if}
	</div>

	<p class="proof">
		The placeholders aren’t random — the app keeps a private list, on your equipment, of what each
		placeholder stands for, and swaps the real names back in after the draft comes home, so your
		finished note reads normally. You can see the exact replaced text any time in <strong
			>“What the AI saw.”</strong
		>
	</p>
</div>

<style>
	.wrap {
		max-width: 760px;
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

	.toggle {
		display: inline-flex;
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 999px;
		padding: 4px;
		gap: 2px;
		margin-bottom: 20px;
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

	.card {
		background: var(--color-panel);
		border: 1px solid var(--color-hairline);
		border-radius: 16px;
		padding: 22px 22px;
	}
	.card .c-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		margin-bottom: 12px;
	}
	.card .c-tag {
		font-size: 11px;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		font-weight: 700;
		color: var(--color-ink-faint);
	}
	.badge {
		font-size: 12px;
		font-weight: 600;
		padding: 3px 10px;
		border-radius: 999px;
	}
	.badge.you {
		background: var(--color-paper);
		color: var(--color-ink-muted);
		border: 1px solid var(--color-hairline);
	}
	.badge.cloud {
		background: var(--color-sage-soft);
		color: var(--color-sage-dark);
	}
	.note {
		font-size: 16px;
		line-height: 1.75;
		color: var(--color-ink);
	}
	.note :global(.tok) {
		border-radius: 5px;
		padding: 0 6px;
		font-weight: 600;
		transition:
			background 0.25s,
			color 0.25s;
	}
	.note :global(.tok.real) {
		background: var(--color-terracotta-soft);
		color: var(--color-terracotta);
	}
	.note :global(.tok.ph) {
		background: var(--color-sage-soft);
		color: var(--color-sage-dark);
		font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
		font-size: 14px;
	}

	.line {
		margin-top: 16px;
		font-size: 14px;
		display: flex;
		gap: 9px;
		align-items: flex-start;
	}
	.line .l-icon {
		font-size: 15px;
		margin-top: 1px;
	}
	.line.safe {
		color: var(--color-sage-dark);
	}
	.line.neutral {
		color: var(--color-ink-muted);
	}
	.line strong {
		color: var(--color-ink);
	}

	.legend {
		margin-top: 20px;
		border-top: 1px solid var(--color-hairline);
		padding-top: 16px;
	}
	.legend .leg-head {
		font-size: 11px;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		font-weight: 700;
		color: var(--color-ink-faint);
		margin-bottom: 10px;
	}
	.leg-grid {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 8px 20px;
	}
	.leg-row {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 13.5px;
	}
	.leg-row .r {
		background: var(--color-terracotta-soft);
		color: var(--color-terracotta);
		border-radius: 4px;
		padding: 0 5px;
		font-weight: 600;
	}
	.leg-row .arrow {
		color: var(--color-ink-faint);
	}
	.leg-row .p {
		background: var(--color-sage-soft);
		color: var(--color-sage-dark);
		border-radius: 4px;
		padding: 0 5px;
		font-weight: 600;
		font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
		font-size: 12.5px;
	}
	.count {
		font-size: 13px;
		color: var(--color-sage-dark);
		font-weight: 600;
		margin-top: 4px;
	}

	.proof {
		margin-top: 24px;
		font-size: 13px;
		color: var(--color-ink-muted);
		border-top: 1px solid var(--color-hairline);
		padding-top: 16px;
	}
	.proof strong {
		color: var(--color-ink);
	}

	@media (max-width: 560px) {
		.leg-grid {
			grid-template-columns: 1fr;
		}
	}
</style>
