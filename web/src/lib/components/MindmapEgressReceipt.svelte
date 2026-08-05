<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->
<script lang="ts">
	/**
	 * The mindmap egress receipt — the privacy line for a mindmap generation, driven by the
	 * REAL provenance the endpoint returned (what actually ran), never the requested model.
	 * Local is calm green; cloud egress is calm ochre (never borrows green, never an alarm);
	 * absent/malformed provenance is the honest pending line, never a false green. Mirrors
	 * TrustReceipt's egress logic; the cloud copy leads with the honesty spine (every node is
	 * still a verbatim quote checked locally, so cloud cannot inject an ungrounded node).
	 *
	 * The caller only mounts this AFTER a generation has completed this session (see
	 * Mindmap.svelte's `generated` flag) — so by the time the pending branch below can render,
	 * the await has already resolved. Its copy is therefore NOT a "still loading" message; it's
	 * the honest statement that the endpoint's provenance couldn't be read, so the run should be
	 * treated as unconfirmed (never a false-green local claim).
	 */
	import type { Provenance } from '$lib/api/activities';
	import { providerLabel } from '$lib/api/models';

	let { provenance = null }: { provenance?: Provenance | null } = $props();

	type Line = { state: 'local' | 'cloud' | 'pending'; color: string; text: string };
	// Color classes match TrustReceipt exactly: local=text-sage, cloud=text-ochre, pending=text-ink-muted.
	const egress = $derived.by((): Line => {
		if (!provenance) {
			return {
				state: 'pending',
				color: 'text-ink-muted',
				text: "Where this ran wasn't reported — treat it as not confirmed."
			};
		}
		if (!provenance.egress) {
			return {
				state: 'local',
				color: 'text-sage',
				text: 'These insights were generated on equipment you control — nothing was sent anywhere.'
			};
		}
		const who = providerLabel(provenance.provider);
		const rawN = Number(provenance.entities_redacted);
		const n = Number.isFinite(rawN) ? rawN : 0;
		const removed =
			n > 0
				? `${n} identifier${n === 1 ? '' : 's'} removed, then the de-identified session text was sent to ${who} to suggest insights.`
				: `The de-identified session text was sent to ${who} to suggest insights (no identifiers were found to remove).`;
		return {
			state: 'cloud',
			color: 'text-ochre',
			text: `${removed} Your raw notes stayed on equipment you control — and every node is still a verbatim quote, checked there.`
		};
	});
</script>

<p
	class="flex items-start gap-1.5 text-xs {egress.color}"
	data-testid="mindmap-egress-receipt"
>
	<span data-testid="receipt-egress" data-state={egress.state}>{egress.text}</span>
</p>
