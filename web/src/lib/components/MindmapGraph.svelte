<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Mindmap Slice 3 — the interactive graph. Renders the SAME node/connection set the list shows
	 * (dismissed nodes filtered; connections pre-filtered server-side). Honesty is on `data-*`, never
	 * color: `data-node-state`, `data-ai-suggested` (keyed on origin/state, matching export.ts::nodeTier, so confirming
	 * doesn't launder the AI label into fact), `data-connection-state`. Selecting a node leads its
	 * detail with the VERBATIM QUOTE (the only asserted fact); the AI framing sits below, marked.
	 * Node positions = the therapist's saved (pos_x,pos_y) if present, else the deterministic computed
	 * layout. Dragging persists via onSavePosition (once, on drop). The list stays the accessible
	 * fallback; nodes here are still keyboard-focusable (Enter selects).
	 */
	import { tick } from 'svelte';
	import { Check, X, Sparkles, RotateCcw, Pencil, Trash2 } from '@lucide/svelte';
	import { computeLayout, contentSize } from '$lib/mindmap/layout';
	import { buildMindmapOutline, PNG_CAPTION } from '$lib/mindmap/export';
	import { absenceCopy, ABSENCE_GLYPH } from '$lib/mindmap/absence';
	import type { MindmapNode, MindmapConnection } from '$lib/api/mindmap';

	let {
		nodes,
		connections,
		onPatchNode,
		onPatchConnection,
		onSavePosition,
		onResetLayout,
		onDeleteNode,
		title = '',
		date = ''
	}: {
		nodes: MindmapNode[];
		connections: MindmapConnection[];
		onPatchNode: (id: string, patch: { state?: string; clinician_label?: string; category?: string }) => void;
		onPatchConnection: (id: string, state: 'confirmed' | 'rejected') => void;
		onSavePosition: (id: string, x: number, y: number) => void;
		onResetLayout: () => void;
		/** Slice 5d: hard-delete (cascades quotes/connections). Distinct from onPatchNode's soft
		 * dismiss — permanent, so the detail panel gates it behind its own confirm step below. */
		onDeleteNode: (id: string) => void;
		/** Slice 5e: an optional client label + session date, threaded down from the host so the
		 * exported outline's header reads like the map it came from. Purely cosmetic — omitting
		 * either just degrades the header to "Insight map" (see `export.ts`). */
		title?: string;
		date?: string;
	} = $props();

	// Slice 5e: copy the map as a tier-honest text outline — mirrors NoteView.copyNote's rich+plain
	// ClipboardItem pattern (fallback to writeText, then an honest error state; never a silent
	// no-op). Built from the SAME `nodes`/`connections` this graph renders — no separate fetch, so
	// the outline can never drift from what's on screen.
	let copyStatus = $state<'idle' | 'copied' | 'error'>('idle');
	let copyTimer: ReturnType<typeof setTimeout>;
	async function copyText() {
		const { plain, html } = buildMindmapOutline(nodes, connections, { title, date });
		try {
			if (navigator.clipboard?.write && typeof ClipboardItem !== 'undefined') {
				await navigator.clipboard.write([
					new ClipboardItem({
						'text/plain': new Blob([plain], { type: 'text/plain' }),
						'text/html': new Blob([html], { type: 'text/html' })
					})
				]);
			} else if (navigator.clipboard?.writeText) {
				await navigator.clipboard.writeText(plain);
			} else {
				throw new Error('clipboard unavailable');
			}
			copyStatus = 'copied';
			clearTimeout(copyTimer);
			copyTimer = setTimeout(() => (copyStatus = 'idle'), 2000);
		} catch {
			copyStatus = 'error';
		}
	}

	// Slice 5e: print the graph as-is. fitView() first so the WHOLE map lands on the page (not
	// whatever ephemeral pan/zoom the clinician happened to be at) — then window.print() once
	// Svelte has actually flushed that new viewBox to the DOM (tick(), not a raw setTimeout/rAF,
	// so it resolves deterministically both in the browser and under fireEvent in tests).
	//
	// Whole-branch fixes (5e review):
	//  (A) `html.printing-mindmap` scopes app.css's @media print block to THIS export — without it,
	//      a native Ctrl+P on any OTHER page (signed note, client list, /about, list-view mindmap)
	//      would print blank, because the print CSS hid `body *` unconditionally. The class is added
	//      here and removed once printing is done — via `afterprint` (fires once the print dialog
	//      closes) with a timeout fallback in case afterprint never fires (jsdom stub, older WebKit).
	//  (B) the legend is forced OPEN so the printed handout's tier markers (dashed/AI/confirmed/
	//      "Your note") are always accompanied by their key, regardless of whether the clinician had
	//      collapsed it on screen.
	//  (C) any active selection is cleared so a transient detail panel (verbatim quote, session
	//      dates, or an edge's ai_reasoning) never ends up printed into a client handout.
	async function printMap() {
		selNode = null;
		selEdge = null;
		const legend = graphEl?.querySelector<HTMLDetailsElement>('[data-testid="graph-legend"]');
		if (legend) legend.open = true;

		document.documentElement.classList.add('printing-mindmap');
		let cleaned = false;
		const cleanup = () => {
			if (cleaned) return;
			cleaned = true;
			document.documentElement.classList.remove('printing-mindmap');
			window.removeEventListener('afterprint', cleanup);
		};
		window.addEventListener('afterprint', cleanup, { once: true });
		setTimeout(cleanup, 3000); // fallback: some environments never fire `afterprint`

		fitView();
		await tick();
		window.print();
	}

	// Slice 5e: export the graph as a PNG. Serializes the live <svg> (XMLSerializer) into an
	// Image, draws it onto a white canvas, then draws an honest tier CAPTION beneath it (canvas 2D
	// text — no html-to-canvas dependency) so a shared image stays interpretable once it leaves the
	// app: the graph's own tier markers (solid/dashed strokes, "Your note", quote glyph) are already
	// SVG and rasterize with it; this caption is what explains them. fitView() first so the whole
	// map is captured, not the ephemeral pan/zoom camera. All local (serialize/canvas/toBlob/<a
	// download>) — no egress. Any failure (jsdom's lack of Image/toBlob rasterization included)
	// lands in the catch as an honest error state, never a silent no-op.
	let pngStatus = $state<'idle' | 'error'>('idle');
	async function exportPng() {
		try {
			fitView();
			await tick(); // flush the fit-view DOM update (mirrors printMap's use of tick() above)
			const clone = svgEl.cloneNode(true) as SVGSVGElement;
			const vb = svgEl.viewBox.baseVal;
			const w = Math.max(1, Math.round(vb.width || svgEl.clientWidth || 1000));
			const h = Math.max(1, Math.round(vb.height || svgEl.clientHeight || 700));
			clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
			clone.setAttribute('width', String(w));
			clone.setAttribute('height', String(h));
			const svgText = new XMLSerializer().serializeToString(clone);
			const url = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(svgText)));
			const img = new Image();
			await new Promise<void>((resolve, reject) => {
				img.onload = () => resolve();
				img.onerror = () => reject(new Error('svg load failed'));
				img.src = url;
			});
			const capH = 16 * (PNG_CAPTION.length + 1);
			const canvas = document.createElement('canvas');
			canvas.width = w;
			canvas.height = h + capH;
			const ctx = canvas.getContext('2d');
			if (!ctx) throw new Error('no 2d context');
			ctx.fillStyle = '#ffffff';
			ctx.fillRect(0, 0, canvas.width, canvas.height);
			ctx.drawImage(img, 0, 0, w, h);
			ctx.fillStyle = '#3a3833';
			ctx.font = '12px sans-serif';
			PNG_CAPTION.forEach((line, i) => ctx.fillText(line, 12, h + 16 + i * 16));
			await new Promise<void>((resolve, reject) =>
				canvas.toBlob((blob) => {
					if (blob) {
						const a = document.createElement('a');
						a.href = URL.createObjectURL(blob);
						a.download = 'mindmap.png';
						a.click();
						URL.revokeObjectURL(a.href);
						resolve();
					} else {
						// never a silent no-op: a null blob (e.g. the canvas failed to rasterize) must
						// land in the honest error state below, not resolve as if nothing went wrong.
						reject(new Error('toBlob returned null'));
					}
				}, 'image/png')
			);
			pngStatus = 'idle';
		} catch {
			pngStatus = 'error';
		}
	}

	const VB_W = 1000;
	const VB_H = 700;

	const ASPECT = VB_H / VB_W; // 0.7 — the viewport shape; the viewBox keeps it to avoid distortion
	const MIN_VIEW_W = 520;     // max zoom-in (~2× on the base canvas)
	const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

	// the view rectangle (content coords) that drives the SVG viewBox. Ephemeral camera — NOT persisted.
	let view = $state({ x: 0, y: 0, w: VB_W });
	let viewH = $derived(view.w * ASPECT);
	let viewBox = $derived(`${view.x} ${view.y} ${view.w} ${viewH}`);

	function clampViewW(w: number): number {
		return Math.max(MIN_VIEW_W, Math.min(w, content.w));
	}
	function clampView(v: { x: number; y: number; w: number }): { x: number; y: number; w: number } {
		const w = clampViewW(v.w);
		const h = w * ASPECT;
		// keep the view over the content; if the view is larger than the content on an axis, center it
		const x = content.w > w ? Math.max(0, Math.min(v.x, content.w - w)) : (content.w - w) / 2;
		const y = content.h > h ? Math.max(0, Math.min(v.y, content.h - h)) : (content.h - h) / 2;
		return { x, y, w };
	}
	/** Frame all live nodes (+padding, letterboxed to the viewport aspect). Auto on mount + Fit button. */
	function fitView() {
		const ns = liveNodes;
		if (ns.length === 0) { view = { x: 0, y: 0, w: content.w }; return; }
		const HALF_W = 180, HALF_H = 63; // generous half-card box for framing (actual cards vary) —
		// sized so a couple of nearby nodes don't already saturate the MIN_VIEW_W zoom floor on fit
		let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
		for (const n of ns) {
			const c = toVB(normPos(n));
			minX = Math.min(minX, c.x - HALF_W); minY = Math.min(minY, c.y - HALF_H);
			maxX = Math.max(maxX, c.x + HALF_W); maxY = Math.max(maxY, c.y + HALF_H);
		}
		const padX = (maxX - minX) * 0.08 + 20, padY = (maxY - minY) * 0.08 + 20;
		minX -= padX; minY -= padY; maxX += padX; maxY += padY;
		let bw = maxX - minX, bh = maxY - minY;
		if (bh / bw > ASPECT) { const nw = bh / ASPECT; minX -= (nw - bw) / 2; bw = nw; }
		else { const nh = bw * ASPECT; minY -= (nh - bh) / 2; bh = nh; }
		const w = clampViewW(bw);
		const cx = minX + bw / 2, cy = minY + bh / 2;
		view = clampView({ x: cx - w / 2, y: cy - (w * ASPECT) / 2, w });
	}
	/** Zoom keeping the content point (cx,cy) fixed on screen. */
	function zoomAbout(cx: number, cy: number, factor: number) {
		const w = clampViewW(view.w * factor);
		const relX = view.w ? (cx - view.x) / view.w : 0.5;
		const relY = viewH ? (cy - view.y) / viewH : 0.5;
		view = clampView({ x: cx - relX * w, y: cy - relY * (w * ASPECT), w });
	}
	const zoomIn = () => zoomAbout(view.x + view.w / 2, view.y + viewH / 2, 1 / 1.25);
	const zoomOut = () => zoomAbout(view.x + view.w / 2, view.y + viewH / 2, 1.25);

	function onWheel(ev: WheelEvent) {
		ev.preventDefault();
		const r = svgEl.getBoundingClientRect();
		const cx = view.x + (r.width ? (ev.clientX - r.left) / r.width : 0.5) * view.w;
		const cy = view.y + (r.height ? (ev.clientY - r.top) / r.height : 0.5) * viewH;
		zoomAbout(cx, cy, Math.exp(ev.deltaY * 0.001));
	}

	// pan the view by dragging empty canvas (node drags are separate — see startDrag + stopPropagation)
	let panning = $state(false);
	let panLast = { x: 0, y: 0 };
	function startPan(ev: PointerEvent) {
		panning = true;
		panLast = { x: ev.clientX, y: ev.clientY };
	}
	function onPanMove(ev: PointerEvent) {
		if (!panning) return;
		const r = svgEl.getBoundingClientRect();
		const dx = r.width ? ((ev.clientX - panLast.x) / r.width) * view.w : 0;
		const dy = r.height ? ((ev.clientY - panLast.y) / r.height) * viewH : 0;
		view = clampView({ ...view, x: view.x - dx, y: view.y - dy });
		panLast = { x: ev.clientX, y: ev.clientY };
	}
	const endPan = () => { panning = false; };

	// frame the map once, after node positions are first available (does NOT re-fit on every change)
	let didInitialFit = false;
	$effect(() => {
		if (!didInitialFit && liveNodes.length > 0) { didInitialFit = true; fitView(); }
	});

	// Slice 5b: narrative5 + cbt framework presets, both mapped to distinct, palette-consistent
	// muted tones — see web/src/lib/api/mindmap.ts::MINDMAP_FRAMEWORKS for the category source.
	const CAT_COLORS: Record<string, string> = {
		Narratives: '#6a86a3',
		Beliefs: '#b08a3e',
		Strategies: '#7d9b76',
		Needs: '#c06a4d',
		Values: '#8a6a93',
		Thoughts: '#4f7a91',
		Emotions: '#b5734a',
		Behaviors: '#6f9668',
		Triggers: '#a85c5c',
		Coping: '#7b7fae'
	};
	const catColor = (c: string) => CAT_COLORS[c] ?? '#7d9b76';

	let liveNodes = $derived(nodes.filter((n) => n.state !== 'dismissed'));
	// content canvas grows with node count so large maps aren't crammed into 1000×700
	let content = $derived(contentSize(liveNodes.length));
	let liveIds = $derived(new Set(liveNodes.map((n) => n.id)));
	// only connections whose BOTH endpoints are visible (mirrors the list's server-side filtering)
	let liveConns = $derived(
		connections.filter((c) => liveIds.has(c.from_node_id) && liveIds.has(c.to_node_id))
	);

	let computed = $derived(
		computeLayout(
			liveNodes.map((n) => ({ id: n.id, category: n.category })),
			liveConns.map((c) => ({ from_node_id: c.from_node_id, to_node_id: c.to_node_id }))
		)
	);

	// live drag override (normalized) so the dragged node follows the pointer before the save commits
	let dragOverride = $state<Record<string, { x: number; y: number }>>({});
	let dragging = $state<string | null>(null);
	let moved = $state(false);

	function normPos(n: MindmapNode): { x: number; y: number } {
		if (dragOverride[n.id]) return dragOverride[n.id];
		if (n.pos_x != null && n.pos_y != null) return { x: n.pos_x, y: n.pos_y };
		return computed.get(n.id) ?? { x: 0.5, y: 0.5 };
	}
	const toVB = (p: { x: number; y: number }) => ({ x: p.x * content.w, y: p.y * content.h });

	let graphEl: HTMLDivElement;
	let svgEl: SVGSVGElement;
	function pointerToNorm(ev: PointerEvent): { x: number; y: number } {
		const r = svgEl.getBoundingClientRect();
		const cx = r.width ? view.x + ((ev.clientX - r.left) / r.width) * view.w : content.w / 2;
		const cy = r.height ? view.y + ((ev.clientY - r.top) / r.height) * viewH : content.h / 2;
		return { x: clamp01(cx / content.w), y: clamp01(cy / content.h) };
	}

	function startDrag(ev: PointerEvent, id: string) {
		dragging = id;
		moved = false;
	}
	function onMove(ev: PointerEvent) {
		if (!dragging) return;
		moved = true;
		dragOverride = { ...dragOverride, [dragging]: pointerToNorm(ev) };
	}
	function endDrag(ev: PointerEvent) {
		if (!dragging) return;
		const id = dragging;
		if (moved) {
			const p = pointerToNorm(ev);
			onSavePosition(id, p.x, p.y);
		}
		dragging = null;
		// NOTE: do NOT reset `moved` here — the click event fires right after pointerup, and
		// pickNode() checks `moved` to suppress selecting a node you just dragged. It is reset
		// at the next startDrag(). A plain click (no move) leaves moved=false -> selects normally.
	}

	// selection
	let selNode = $state<string | null>(null);
	let selEdge = $state<string | null>(null);
	// Slice 5d: delete is permanent (hard-delete, cascades) — gated behind its own confirm step,
	// mirroring the destructive-confirm pattern elsewhere (e.g. Delete draft). Reset whenever the
	// selection changes so a stale "confirming" state never survives to a differently-selected node.
	let deleteConfirm = $state(false);

	// inline label editing (graph detail) — mirrors the per-session list's proven pattern
	let editingId = $state<string | null>(null);
	let editValue = $state('');
	function startEditLabel(n: MindmapNode) {
		editingId = n.id;
		editValue = n.clinician_label ?? n.ai_label;
	}
	function saveLabel(id: string) {
		const v = editValue.trim();
		if (!v) return; // empty = no-op, matches the list
		onPatchNode(id, { clinician_label: v });
		editingId = null;
	}

	function pickNode(id: string) {
		if (moved) return; // a drag isn't a click
		selNode = id;
		selEdge = null;
		editingId = null;
		deleteConfirm = false;
	}
	function pickEdge(id: string) {
		selEdge = id;
		selNode = null;
		editingId = null;
		deleteConfirm = false;
	}

	let selectedNode = $derived(liveNodes.find((n) => n.id === selNode) ?? null);
	let selectedEdge = $derived(liveConns.find((c) => c.id === selEdge) ?? null);
	// `?? ''` guards a malformed/incomplete node (should never happen from a well-formed API
	// response) from crashing the card-width computation below rather than rendering a truthful
	// (if blank) label.
	const displayLabel = (n: MindmapNode) => n.clinician_label ?? n.ai_label ?? '';
	/** Whose CLAIM this is — deliberately not whose WORDS it is.
	 *
	 *  Keyed on `origin`/`state` to match `$lib/mindmap/export.ts::nodeTier` exactly, so the screen
	 *  and the artifact that survives the app agree. It used to key on `clinician_label == null`,
	 *  which meant rewording a node cleared its AI marker: an editorial act read as an endorsement.
	 *  The export never worked that way ("authorship of the label ≠ the node's tier"), so the
	 *  record was stricter than the screen — the safe direction, but a divergence, and the screen
	 *  is the one a clinician actually reads before deciding whether to rely on a line.
	 *
	 *  Only ENDORSEMENT retires the marker. `displayLabel` still prefers her wording; what she
	 *  wrote and what the model proposed are separate columns (`clinician_label` / `ai_label`),
	 *  so neither this rule nor the edit ever destroys the other's version. */
	const isAi = (n: MindmapNode) => n.origin !== 'clinician' && n.state !== 'confirmed';
	/** Whose WORDS these are — the other half of the question `isAi` answers.
	 *
	 *  Endorsing a node retires its CLAIM marker, correctly: she vouched for it. It does not
	 *  rewrite the label, so a confirmed node she never reworded still reads in the model's
	 *  words. The graph used to drop every AI signal on confirm and show a lone green check,
	 *  while the LIST view kept its badge (`Mindmap.svelte`, keyed on `clinician_label == null`
	 *  regardless of state) — so the surface built to keep authorship visible said LESS about
	 *  the same node than the plain list did.
	 *
	 *  Deliberately NOT folded into `isAi`: that one must keep matching `export.ts::nodeTier`
	 *  so the screen and the exported artifact agree on tier. These are two different facts and
	 *  they get two different marks. */
	const isAiWorded = (n: MindmapNode) => n.origin !== 'clinician' && n.clinician_label == null;
	const edgePath = (c: MindmapConnection) => {
		const a = toVB(normPos(liveNodes.find((n) => n.id === c.from_node_id)!));
		const b = toVB(normPos(liveNodes.find((n) => n.id === c.to_node_id)!));
		const mx = (a.x + b.x) / 2;
		const my = (a.y + b.y) / 2 - 28;
		return `M ${a.x} ${a.y} Q ${mx} ${my} ${b.x} ${b.y}`;
	};
</script>

<div class="flex flex-col gap-3" data-testid="mindmap-graph" bind:this={graphEl}>
	<!-- Slice 5e: hidden on screen, shown only in the @media print layout (app.css) — the graph
	     <svg> carries no title/date of its own, so paper/PDF output needs this to identify the map. -->
	<div data-testid="mindmap-print-header" class="mindmap-print-only">
		<strong>Insight map</strong>{#if title} · {title}{/if}{#if date} · {date}{/if}
	</div>
	<!-- NOTE: this control bar is placed AFTER the graph <svg> in DOM order (and pulled back above
	     it visually with `order: -1`) so the graph's own <svg> is the first <svg> under this root —
	     the RotateCcw icon below also renders an inline <svg>, and a naive `querySelector('svg')`
	     (as used for pointer math) must resolve to the graph, not the icon. -->
	<svg
		bind:this={svgEl}
		viewBox={viewBox}
		class="w-full rounded-xl border border-hairline bg-paper"
		style="order: 0; aspect-ratio: {VB_W} / {VB_H}; touch-action: none;"
		role="img"
		aria-label="Insight mindmap graph. Use the list view for a fully accessible reading."
		onpointermove={(e) => { onMove(e); onPanMove(e); }}
		onpointerup={(e) => { endDrag(e); endPan(); }}
		onpointerleave={(e) => { endDrag(e); endPan(); }}
		onwheel={onWheel}
	>
		<!-- full-canvas transparent pan surface behind edges/nodes; empty-canvas drag => pan -->
		<rect x="0" y="0" width={content.w} height={content.h} fill="transparent"
			data-testid="graph-pan-surface" style="cursor:grab" role="presentation"
			onpointerdown={startPan} />

		<!-- edges behind nodes -->
		{#each liveConns as c (c.id)}
			{@const d = edgePath(c)}
			<path
				{d}
				fill="none"
				stroke={c.state === 'confirmed' ? '#6b6862' : '#b08a3e'}
				stroke-width={c.state === 'confirmed' ? 2 : 1.6}
				stroke-dasharray={c.state === 'confirmed' ? 'none' : '6 5'}
				opacity={c.state === 'confirmed' ? 1 : 0.85}
				data-testid="graph-edge"
				data-connection-state={c.state}
				class={selEdge === c.id ? 'is-sel' : ''}
				style="cursor:pointer"
				role="presentation"
				onclick={() => pickEdge(c.id)}
			/>
			<!-- wider transparent hit-target laid over the same path — the visible stroke above is
			     thin, so this makes the edge easier to click without changing what's testid'd/asserted -->
			<path {d} fill="none" stroke="transparent" stroke-width="16" style="cursor:pointer"
				onclick={() => pickEdge(c.id)} role="presentation" />
		{/each}

		<!-- nodes -->
		{#each liveNodes as n (n.id)}
			{@const p = toVB(normPos(n))}
			{@const col = catColor(n.category)}
			{@const label = displayLabel(n)}
			{@const labelText = label.length > 40 ? label.slice(0, 39) + '…' : label}
			{@const cardWidth = Math.max(156, Math.round(labelText.length * 7.6 + 43))}
			<g
				transform={`translate(${p.x - cardWidth / 2} ${p.y - 30})`}
				data-testid="graph-node"
				data-node-state={n.state}
				data-ai-suggested={isAi(n)}
				data-origin={n.origin ?? 'ai'}
				style="cursor:pointer"
				tabindex="0"
				role="button"
				aria-label={`${n.category}: ${label} — ${n.state}${isAiWorded(n) ? ', AI words' : ''}`}
				onpointerdown={(e) => { e.stopPropagation(); startDrag(e, n.id); }}
				onclick={() => pickNode(n.id)}
				onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); moved = false; pickNode(n.id); } }}
			>
				<rect width={cardWidth} height="60" rx="12" fill={col + '22'} stroke={col}
					stroke-width={n.state === 'confirmed' ? 1.8 : 1.5}
					stroke-dasharray={n.state === 'confirmed' ? 'none' : '4 3'}
					class={selNode === n.id ? 'node-sel' : ''} />
				<rect width="5" height="60" rx="2" fill={col} />
				<text x="13" y="18" font-size="9.5" fill={col} font-weight="600"
					style="text-transform:uppercase;letter-spacing:.04em">{n.category}</text>
				<text
					x="13" y="38" font-size="14" fill="#2b2a28" font-weight="500"
					data-testid="graph-node-label" data-ai-suggested={isAi(n)}
				>{labelText}</text>
				{#if n.origin === 'clinician'}
					<text x="13" y="52" font-size="9" fill="#4f6b49" font-weight="600" data-testid="node-your-note">Your note</text>
				{:else if n.quote}
					<text x="13" y="52" font-size="9" fill="#4f6b49" data-testid="node-quote-backed">&#10077; quote-backed</text>
				{:else}
					<text x="13" y="52" font-size="9" fill="#a49c8d" data-testid="node-quote-absent">{ABSENCE_GLYPH}</text>
				{/if}
				{#if (n.session_count ?? 1) > 1}
					<text x={cardWidth - 6} y="52" text-anchor="end" font-size="8.5" fill="#4f6b49"
						data-testid="graph-node-weight">supported by {n.session_count} sessions</text>
				{/if}
				{#if n.state === 'confirmed'}
					<circle cx={cardWidth - 16} cy="15" r="8" fill="#4f6b49" />
					<path d={`M ${cardWidth - 20} 15 l 3 3 l 5 -6`} stroke="#fff" stroke-width="1.6" fill="none" />
					{#if isAiWorded(n)}
						<!-- Endorsed by her, still worded by the model. Ochre, not green: it is not a
						     second endorsement mark, and colour is never the only carrier (data-*). -->
						<text x={cardWidth - 29} y="18.5" text-anchor="end" font-size="8.5" fill="#b08a3e"
							font-weight="700" data-testid="node-ai-worded" data-ai-worded="true"
							style="text-transform:uppercase;letter-spacing:.04em">AI words</text>
					{/if}
				{:else}
					<circle cx={cardWidth - 16} cy="15" r="8" fill="#b08a3e" />
					<text x={cardWidth - 16} y="18.5" text-anchor="middle" font-size="9" fill="#fff" font-weight="700">AI</text>
				{/if}
			</g>
		{/each}
	</svg>

	<div class="flex items-center justify-between gap-2" style="order: -1">
		<p class="text-xs text-ink-faint">
			Drag to arrange — your layout is saved. Quotes are verbatim; labels and links are the model's
			reading, yours to confirm.
		</p>
		<div class="flex shrink-0 items-center gap-1">
			<button type="button" aria-label="Zoom out"
				class="flex h-6 w-6 items-center justify-center rounded-md border border-hairline text-sm text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="graph-zoom-out" onclick={zoomOut}>&minus;</button>
			<button type="button" aria-label="Zoom in"
				class="flex h-6 w-6 items-center justify-center rounded-md border border-hairline text-sm text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="graph-zoom-in" onclick={zoomIn}>+</button>
			<button type="button"
				class="rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="graph-zoom-fit" onclick={fitView}>Fit</button>
			<button type="button"
				class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
				data-testid="graph-reset" onclick={() => { dragOverride = {}; onResetLayout(); }}>
				<RotateCcw class="h-3 w-3" aria-hidden="true" /> Reset arrangement
			</button>
			<button type="button" data-testid="copy-mindmap-text" onclick={copyText}
				class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted hover:bg-paper">
				{copyStatus === 'copied' ? 'Copied' : copyStatus === 'error' ? 'Copy failed' : 'Copy text'}
			</button>
			<button type="button" data-testid="print-mindmap" onclick={printMap}
				class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted hover:bg-paper">Print</button>
			<button type="button" data-testid="export-mindmap-png" onclick={exportPng}
				class="rounded-md border border-hairline bg-panel px-2 py-1 text-xs text-ink-muted hover:bg-paper">
				{pngStatus === 'error' ? 'Export failed' : 'PNG'}
			</button>
		</div>
	</div>

	<!-- How to read this map — the honesty is in the ENCODING, made legible. Text carries the
	     meaning; the swatches only echo the graph's own strokes (no color-only signal). -->
	<details class="rounded-xl border border-hairline bg-paper px-4 py-2.5 text-xs" data-testid="graph-legend" open>
		<summary class="cursor-pointer font-medium text-ink-muted">How to read this map</summary>
		<ul class="mt-2 flex flex-col gap-1.5 text-ink-muted">
			<li class="flex items-center gap-2">
				<svg width="34" height="8" aria-hidden="true"><line x1="0" y1="4" x2="34" y2="4" stroke="#6b6862" stroke-width="2" /></svg>
				<span><strong class="font-medium text-ink">solid line</strong> — a connection you confirmed</span>
			</li>
			<li class="flex items-center gap-2">
				<svg width="34" height="8" aria-hidden="true"><line x1="0" y1="4" x2="34" y2="4" stroke="#b08a3e" stroke-width="1.6" stroke-dasharray="6 5" /></svg>
				<span><strong class="font-medium text-ink">amber dashed line</strong> — an AI-suggested connection, not yet confirmed</span>
			</li>
			<li class="flex items-center gap-2">
				<svg width="34" height="16" aria-hidden="true"><rect x="1" y="1" width="32" height="14" rx="4" fill="none" stroke="#7d9b76" stroke-width="1.5" stroke-dasharray="4 3" /></svg>
				<span><strong class="font-medium text-ink">dashed node</strong> — not yet confirmed · <strong class="font-medium text-ink">solid node</strong> — you confirmed it</span>
			</li>
			<li class="pt-1 text-ink-faint">
				An <strong class="font-medium text-ink">AI-suggested</strong> node is normally backed by a <strong class="font-medium text-ink">verbatim quote</strong> — the only asserted fact. If that quote is gone, the card says so (or makes no claim, if why isn't known) instead of showing one that no longer exists. The node color is its AI-suggested category. A node's label shows an <strong class="font-medium text-ink">AI-suggested</strong> marker until you confirm it. Rewording it in your own words changes the wording, not who proposed it — the marker stays until you endorse it, and an exported copy says the same. Confirming retires that marker but does not rewrite the label, so a confirmed node you never reworded keeps a smaller <strong class="font-medium text-ink">AI words</strong> note: you vouched for the point, the sentence is still the model's. Click any node or line for the receipt.
			</li>
			<li class="pt-1 text-ink-faint">
				A node or connection you add yourself is marked <strong class="font-medium text-ink">Your note</strong> / <strong class="font-medium text-ink">yours</strong> — written by you, no quote attached.
			</li>
		</ul>
	</details>

	<!-- detail panel -->
	{#if selectedNode}
		{@const n = selectedNode}
		<div class="rounded-xl border border-hairline bg-panel p-4" data-testid="graph-detail">
			{#if n.origin === 'clinician'}
				<p class="flex items-center gap-1.5 text-[10px] font-semibold tracking-wide text-sage-dark uppercase">
					Your note
				</p>
				<p class="mt-1 text-sm text-ink" data-testid="graph-detail-written-by-you">Written by you</p>
			{:else if n.quote}
				<p class="flex items-center gap-1.5 text-[10px] font-semibold tracking-wide text-sage-dark uppercase">
					Verbatim from the note (fact)
				</p>
				<blockquote
					class="mt-1 rounded-r-lg border-l-[3px] border-sage bg-sage-soft py-2 pl-3 text-sm text-ink"
					data-testid="graph-detail-quote"
				>&ldquo;{n.quote}&rdquo;</blockquote>
				<p class="mt-1 text-[11px] text-ink-faint" data-testid="graph-detail-attribution">
					{n.session_date ? `— from session ${n.session_date}` : '— session date not recorded'}
				</p>
				{#if (n.session_count ?? 1) > 1 && n.groundings}
					<div class="mt-2" data-testid="graph-detail-groundings">
						<p class="text-[10px] font-semibold tracking-wide text-sage-dark uppercase">
							Supported by {n.session_count} sessions
						</p>
						<ul class="mt-1 flex flex-col gap-1">
							{#each n.groundings as g}
								<li class="rounded border-l-2 border-sage/40 pl-2 text-xs text-ink-muted">
									&ldquo;{g.quote}&rdquo;
									<span class="text-ink-faint">{g.session_date ? `— session ${g.session_date}` : '— session date not recorded'}</span>
								</li>
							{/each}
						</ul>
					</div>
				{/if}
			{:else}
				<p class="flex items-center gap-1.5 text-[10px] font-semibold tracking-wide text-ink-faint uppercase">
					Source not available
				</p>
				<p class="mt-1 text-sm text-ink-muted" data-testid="graph-detail-quote-absent">
					{absenceCopy(n.source_absence)}
				</p>
			{/if}
			<div class="my-3 h-px bg-hairline"></div>
			{#if editingId === n.id}
				<div class="flex items-center gap-1.5">
					<input
						type="text"
						class="flex-1 rounded border border-hairline bg-paper px-1.5 py-1 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sage"
						data-testid="graph-label-input"
						bind:value={editValue}
					/>
					<button type="button" class="rounded p-1 text-sage hover:bg-sage-soft"
						data-testid="graph-label-save" onclick={() => saveLabel(n.id)}>
						<Check class="h-3.5 w-3.5" aria-hidden="true" />
					</button>
					<button type="button" class="rounded p-1 text-ink-faint hover:bg-hairline/60"
						data-testid="graph-label-cancel" onclick={() => (editingId = null)}>
						<X class="h-3.5 w-3.5" aria-hidden="true" />
					</button>
				</div>
			{:else}
				<p
					class="text-sm font-medium text-ink"
					data-testid="graph-detail-ai-label"
					data-ai-suggested={isAi(n)}
				>
					{displayLabel(n)}
					{#if isAi(n)}
						<span class="ml-1 inline-flex items-center gap-0.5 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase">
							<Sparkles class="h-2.5 w-2.5" aria-hidden="true" /> AI-suggested
						</span>
					{/if}
				</p>
			{/if}
			<div class="mt-3 flex flex-wrap items-center gap-1.5">
				{#if n.state !== 'confirmed'}
					<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage"
						data-testid="graph-node-confirm" onclick={() => onPatchNode(n.id, { state: 'confirmed' })}>
						<Check class="h-3 w-3" aria-hidden="true" /> Confirm
					</button>
				{/if}
				{#if editingId !== n.id}
					<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-muted hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
						data-testid="graph-edit-label-toggle" onclick={() => startEditLabel(n)}>
						<Pencil class="h-3 w-3" aria-hidden="true" /> Edit label
					</button>
				{/if}
				<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
					data-testid="graph-node-dismiss" onclick={() => onPatchNode(n.id, { state: 'dismissed' })}>
					<X class="h-3 w-3" aria-hidden="true" /> Dismiss
				</button>
				{#if deleteConfirm}
					<span class="text-xs text-ink-muted">Delete this node? This can't be undone.</span>
					<button type="button" class="flex items-center gap-1 rounded-md border border-terracotta px-2 py-1 text-xs font-medium text-terracotta hover:bg-terracotta/10 focus-visible:ring-2 focus-visible:ring-sage"
						data-testid="mindmap-delete-confirm" onclick={() => { onDeleteNode(n.id); deleteConfirm = false; }}>
						<Trash2 class="h-3 w-3" aria-hidden="true" /> Delete
					</button>
					<button type="button" class="text-xs text-ink-faint hover:text-ink-muted"
						onclick={() => (deleteConfirm = false)}>Cancel</button>
				{:else}
					<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
						data-testid="mindmap-delete-node" onclick={() => (deleteConfirm = true)}>
						<Trash2 class="h-3 w-3" aria-hidden="true" /> Delete
					</button>
				{/if}
			</div>
		</div>
	{:else if selectedEdge}
		{@const c = selectedEdge}
		<div class="rounded-xl border border-hairline bg-panel p-4" data-testid="graph-detail">
			<p class="text-sm font-medium text-ink">
				{c.from_label} <span class="mx-1 text-ink-faint">⟷</span> {c.to_label}
			</p>
			{#if c.ai_suggested}
				<p class="mt-2 flex items-start gap-1.5 text-xs text-ink-muted italic"
					data-testid="graph-detail-reasoning" data-ai-suggested={c.ai_suggested}>
					<span class="mt-0.5 shrink-0 rounded bg-ochre-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-ochre uppercase not-italic">AI</span>
					{c.ai_reasoning}
				</p>
			{:else}
				<p class="mt-2 flex items-center gap-1.5 text-xs text-ink-muted" data-testid="connection-manual">
					<span class="shrink-0 rounded bg-sage-soft px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-sage-dark uppercase">yours</span>
					You drew this connection.
				</p>
			{/if}
			{#if c.state !== 'confirmed'}
				<div class="mt-3 flex items-center gap-1.5">
					<button type="button" class="flex items-center gap-1 rounded-md border border-sage/40 px-2 py-1 text-xs font-medium text-sage-dark hover:bg-sage-soft focus-visible:ring-2 focus-visible:ring-sage"
						data-testid="graph-conn-confirm" onclick={() => onPatchConnection(c.id, 'confirmed')}>
						<Check class="h-3 w-3" aria-hidden="true" /> Confirm
					</button>
					<button type="button" class="flex items-center gap-1 rounded-md border border-hairline px-2 py-1 text-xs text-ink-faint hover:bg-hairline/40 focus-visible:ring-2 focus-visible:ring-sage"
						data-testid="graph-conn-reject" onclick={() => onPatchConnection(c.id, 'rejected')}>
						<X class="h-3 w-3" aria-hidden="true" /> Reject
					</button>
				</div>
			{/if}
		</div>
	{/if}
</div>

<style>
	.node-sel { stroke: #2b2a28; stroke-width: 2.5; stroke-dasharray: none; }
	.is-sel { opacity: 1; }
</style>
