<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Settings: the deliberate home for every control that isn't part of the
	 * capture -> review -> sign happy path (design spec §3 — "Settings is the
	 * home for default format, model selection, and the Simple-mode toggle").
	 * Three workspace-level defaults live here, all persisted to
	 * `localStorage` via `$lib/stores/settings.svelte` (see that store's
	 * header comment for why localStorage rather than a DB row in M1a):
	 *
	 *  - Default note format — seeds `CaptureForm`'s per-note override.
	 *  - Default model — a live, discovered catalog (`GET /v1/models` via the
	 *    `/api/models` proxy), grouped by provider with per-group
	 *    availability. `CaptureForm` forwards `settings.defaultModel` on
	 *    every generate call (`services/api/app/activities.py`'s `generate`
	 *    accepts and honors the `?model=` query param), so picking a model
	 *    here changes what actually drafts the next note. Cloud-tagged
	 *    entries still route every note through the privacy (anonymization)
	 *    firewall before anything leaves the machine, and fail closed with
	 *    an honest error if no gateway key is configured.
	 *  - Simple mode — routed through `settings.setSimpleMode` so the choice
	 *    is remembered, but the live value itself stays on the shared `ui`
	 *    store (Shell and everything else already reads it from there).
	 *
	 * Unlike the per-client working state elsewhere in the app, none of this
	 * is cleared by FR-CM-4 isolation — these are workspace defaults, not
	 * activity state, and are meant to survive client switches and reloads.
	 */
	import { ArrowLeft } from '@lucide/svelte';
	import { Switch } from 'bits-ui';
	import { onMount } from 'svelte';
	import { NOTE_FORMATS } from '$lib/api/activities';
	import { modelLabel, keySourceLabel, PROVIDER_LABELS } from '$lib/api/models';
	import { setCredential, clearCredential } from '$lib/api/credentials';
	import {
		getRetentionDefaults,
		setRetentionDefaults,
		type RetentionDefaults,
		type RetentionDefaultsPatch
	} from '$lib/api/retention';
	import { ui } from '$lib/stores/ui.svelte';
	import { settings } from '$lib/stores/settings.svelte';

	let retention = $state<RetentionDefaults | null>(null);
	let retentionError = $state('');
	/** The amend cost of this workspace default, stated as a default rather than a guarantee.
	 *
	 *  `amend_checkable` (api/app/retention.py) is `has_therapist_text AND NOT transcript_derived`,
	 *  so a note taken from a session recording is never checkable no matter what this switch says.
	 *  The unqualified promise this used to make would therefore be false on those notes — the same
	 *  defect as `SourcePanel`'s per-note hint, one scope wider. Nothing here can know which note
	 *  she will amend, so it names the limit without naming a cause (the flag is false for several
	 *  different reasons) and points at the note itself, which does know.
	 *
	 *  A JS string, not template prose, so no formatter can reflow it: a wrapped string carries its
	 *  newlines and tabs into the DOM, and the test below asserts the sentence exactly. */
	const AMEND_COST =
		"Keeping your own notes is what lets the app check a later amendment against what you originally wrote, on the notes where that check is possible at all. Without them an amendment can still be made — it just can't be checked, and the note will say so. Each note tells you where it stands before you amend it.";
	// Disables BOTH switches for the duration of any in-flight save — not just the one being
	// dragged. Two clicks inside one LAN round-trip is the ordinary flow (setting both toggles
	// on first visit), and without this, either (a) two concurrent PUTs can return out of
	// order, so the earlier click's stale response overwrites the later click's real value, or
	// (b) a later click's failure handler reverts to a `before` snapshot taken before an
	// earlier, already-succeeded save landed — showing a setting that isn't what the server
	// holds. Serializing removes both races: nothing can call `updateRetention` again until the
	// in-flight one has resolved and `retention` reflects its outcome.
	let retentionSaving = $state(false);

	async function loadRetention() {
		try {
			retention = await getRetentionDefaults();
		} catch {
			retentionError = 'Could not load your session-material settings — is the app running?';
		}
	}

	onMount(() => {
		if (!settings.modelsLoaded) settings.refreshModels();
		loadRetention();
	});

	async function updateRetention(patch: RetentionDefaultsPatch) {
		const before = retention;
		retentionSaving = true;
		try {
			retentionError = '';
			retention = await setRetentionDefaults(patch);
		} catch {
			retentionError = 'Could not save that — your setting is unchanged.';
			// Switch.Root's `checked` is an unbound bindable prop: it optimistically flips its own
			// local copy on click before `onCheckedChange` (this handler) even runs. Re-assigning
			// `retention` to a fresh object — even with the SAME values as `before` — is what makes
			// Svelte re-push the true, unchanged value down into the switch and overwrite that
			// optimistic flip. Leaving `retention` untouched here would NOT do that: with no
			// reactive dependency of the switch's `checked` prop having changed, the toggle would
			// keep showing the failed, unsaved state.
			if (before) retention = { ...before };
		} finally {
			retentionSaving = false;
		}
	}

	let keyInputs = $state<Record<string, string>>({});
	let keyBusy = $state<Record<string, boolean>>({});
	let keyError = $state<Record<string, string>>({});

	async function saveKey(provider: string) {
		const key = (keyInputs[provider] ?? '').trim();
		if (!key) return;
		keyBusy[provider] = true;
		try {
			keyError[provider] = '';
			await setCredential(provider, key);
			keyInputs[provider] = '';
			await settings.refreshModels();
		} catch {
			keyError[provider] = 'Could not save your key — is the app running?';
		} finally {
			keyBusy[provider] = false;
		}
	}

	async function clearKey(provider: string) {
		keyBusy[provider] = true;
		try {
			keyError[provider] = '';
			await clearCredential(provider);
			await settings.refreshModels();
		} catch {
			keyError[provider] = 'Could not clear your key — is the app running?';
		} finally {
			keyBusy[provider] = false;
		}
	}
</script>

<svelte:head>
	<title>Settings — TherapyNotes</title>
</svelte:head>

<div class="mx-auto flex min-h-dvh max-w-2xl flex-col gap-8 bg-paper px-6 py-10 text-ink">
	<a
		href="/"
		class="flex w-fit items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-ink-muted transition-colors hover:bg-sage-soft hover:text-sage"
		data-testid="back-to-workspace"
	>
		<ArrowLeft class="h-4 w-4" aria-hidden="true" />
		Back to workspace
	</a>

	<div>
		<h1 class="font-display text-2xl font-medium">Settings</h1>
		<p class="mt-1 text-sm text-ink-muted" data-testid="settings-subtitle">
			Defaults for new sessions. Nothing here rewrites a note already in progress — the
			session-material settings below apply to every note you sign from now on. Format, model,
			and Simple mode are saved on this device; provider keys and session-material settings are
			saved to your account instead.
		</p>
	</div>

	<section
		class="flex flex-col gap-3 rounded-xl border border-hairline bg-panel p-5"
		data-testid="settings-default-format"
	>
		<div>
			<h2 class="text-sm font-medium text-ink">Default note format</h2>
			<p class="text-xs text-ink-muted">
				Used to start a new session note — still overridable per note from the capture form.
			</p>
		</div>
		<div class="flex w-fit rounded-full border border-hairline bg-paper p-0.5">
			{#each NOTE_FORMATS as fmt (fmt)}
				<button
					type="button"
					aria-pressed={settings.defaultFormat === fmt}
					data-testid="settings-format-option-{fmt}"
					class="rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors
						{settings.defaultFormat === fmt
						? 'bg-sage-soft text-sage-dark'
						: 'text-ink-faint hover:text-ink-muted'}"
					onclick={() => settings.setDefaultFormat(fmt)}
				>
					{fmt}
				</button>
			{/each}
		</div>
	</section>

	<section
		class="flex flex-col gap-3 rounded-xl border border-hairline bg-panel p-5"
		data-testid="settings-default-model"
	>
		<div>
			<h2 class="text-sm font-medium text-ink">Default model</h2>
			<p class="text-xs text-ink-muted">
				The model used to generate new notes. Cloud models de-identify every note through the
				privacy firewall before it leaves.
			</p>
		</div>
		<div class="flex flex-col gap-2">
			<div class="flex items-center justify-between">
				<span class="text-xs text-ink-muted">Choose from the models each provider offers.</span>
				<button
					type="button"
					class="rounded px-2 py-1 text-xs text-ink-muted hover:bg-sage-soft/50"
					data-testid="settings-model-refresh"
					onclick={() => settings.refreshModels()}
				>
					Refresh
				</button>
			</div>
			{#each settings.modelGroupsForDisplay as group (group.provider)}
				<div class="flex flex-col gap-1.5">
					<div class="flex items-center gap-2">
						<span class="text-xs font-medium text-ink-muted"
							>{PROVIDER_LABELS[group.provider] ?? group.provider}</span
						>
						<span class="text-[10px] text-ink-faint">Tier {group.tier}</span>
						{#if !group.available}
							<span class="text-[10px] text-terracotta" data-testid="group-unavailable-{group.provider}">
								needs a configured API key
							</span>
						{/if}
					</div>
					{#each group.models as m (m.id)}
						{@const selected = settings.defaultModel === m.id}
						<label
							class="flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 transition-colors
								{selected ? 'border-sage/40 bg-sage-soft' : 'border-hairline hover:bg-sage-soft/50'}
								{group.available ? '' : 'cursor-not-allowed opacity-50'}"
							data-testid="settings-model-option-{m.id}"
						>
							<input
								type="radio"
								name="default-model"
								class="mt-0.5 h-3.5 w-3.5 accent-sage-dark"
								checked={selected}
								disabled={!group.available}
								onchange={() => settings.setDefaultModel(m.id)}
							/>
							<span class="flex flex-col">
								<span class="text-sm font-medium {selected ? 'text-sage-dark' : 'text-ink'}"
									>{modelLabel(m)}</span
								>
								<span class="text-xs text-ink-faint">{m.id}</span>
							</span>
						</label>
					{/each}
				</div>
			{/each}
		</div>
	</section>

	<section
		class="flex flex-col gap-3 rounded-xl border border-hairline bg-panel p-5"
		data-testid="provider-keys-section"
	>
		<div class="flex flex-col gap-0.5">
			<h2 class="font-display text-lg font-medium">Cloud provider keys</h2>
			<span class="text-xs text-ink-muted" data-testid="provider-keys-persistence">
				<!-- One source line, asserted with full-string equality: Svelte does not collapse a
				     string wrapped across source lines. Names the ACCOUNT as the home of the key,
				     because the page subtitle already promises "provider keys … are saved to your
				     account instead" — and this line used to contradict it, siting the same keys on
				     the reader's own machine. They live in the gateway's encrypted store. -->
				{#if settings.credentialPersistence}
					Your keys are saved to your account, encrypted, on equipment you control — they persist across restarts.
				{:else}
					Keys you enter are kept only while the app is running and are never written to disk —
					you'll re-enter them after a restart.
				{/if}
			</span>
		</div>
		{#each settings.modelGroupsForDisplay.filter((g) => g.tier > 1) as group (group.provider)}
			<div class="flex flex-col gap-1.5 rounded-lg border border-hairline px-3 py-2.5" data-testid="provider-key-{group.provider}">
				<div class="flex items-center gap-2">
					<span class="text-sm font-medium">{PROVIDER_LABELS[group.provider] ?? group.provider}</span>
					<span class="text-[10px] text-ink-faint" data-testid="key-source-{group.provider}">
						{keySourceLabel(group.key_source ?? 'none', settings.credentialPersistence)}
					</span>
				</div>
				<div class="flex items-center gap-2">
					<input
						type="password"
						placeholder="Paste your API key"
						bind:value={keyInputs[group.provider]}
						data-testid="key-input-{group.provider}"
						aria-label={`${PROVIDER_LABELS[group.provider] ?? group.provider} API key`}
						disabled={keyBusy[group.provider]}
						class="flex-1 rounded-md border border-hairline bg-paper px-2 py-1.5 text-sm"
					/>
					<button
						type="button"
						onclick={() => saveKey(group.provider)}
						disabled={keyBusy[group.provider] || !(keyInputs[group.provider] ?? '').trim()}
						data-testid="key-save-{group.provider}"
						class="rounded-md bg-sage px-3 py-1.5 text-sm text-paper disabled:opacity-50"
					>Save</button>
					{#if group.key_source === 'byok'}
						<button
							type="button"
							onclick={() => clearKey(group.provider)}
							disabled={keyBusy[group.provider]}
							data-testid="key-clear-{group.provider}"
							class="rounded-md border border-hairline px-3 py-1.5 text-sm"
						>Clear</button>
					{/if}
				</div>
				{#if keyError[group.provider]}
					<span class="text-[10px] text-terracotta" data-testid="key-error-{group.provider}"
						>{keyError[group.provider]}</span
					>
				{/if}
			</div>
		{/each}
	</section>

	<section
		class="flex flex-col gap-4 rounded-xl border border-hairline bg-panel p-5"
		data-testid="retention-section"
	>
		<div class="flex flex-col gap-0.5">
			<h2 class="font-display text-lg font-medium">Session material</h2>
			<p class="text-xs text-ink-muted">
				When you sign a note, the app can either keep the material the note was written from, or
				delete it. Anything kept stays on equipment you control — keeping it doesn't send it
				anywhere new. Saved to your account, so it applies wherever you sign in.
			</p>
			<p class="text-xs text-ink-muted" data-testid="retention-amend-cost">{AMEND_COST}</p>
		</div>

		{#if retentionError}
			<p class="text-xs text-terracotta" role="alert" data-testid="retention-error">
				{retentionError}
			</p>
		{/if}

		{#if !retention && !retentionError}
			<p class="text-xs text-ink-faint" data-testid="retention-loading">
				Loading your session-material settings…
			</p>
		{/if}

		{#if retention}
			<div
				class="flex items-center justify-between gap-4 rounded-lg border border-hairline px-3 py-2.5"
				data-testid="retention-therapist-source"
			>
				<div>
					<h3 class="text-sm font-medium text-ink">Keep my own notes</h3>
					<p class="text-xs text-ink-muted">
						What you typed or dictated about the session — your own account of it.
					</p>
				</div>
				<Switch.Root
					checked={retention.retain_therapist_source}
					onCheckedChange={(v) => updateRetention({ retain_therapist_source: v })}
					disabled={retentionSaving}
					aria-label="Keep my own notes after signing"
					class="relative h-5 w-9 shrink-0 rounded-full bg-hairline transition-colors data-[state=checked]:bg-sage disabled:opacity-50"
				>
					<Switch.Thumb
						class="block h-4 w-4 translate-x-0.5 rounded-full bg-panel shadow transition-transform data-[state=checked]:translate-x-[18px]"
					/>
				</Switch.Root>
			</div>

			<div
				class="flex items-center justify-between gap-4 rounded-lg border border-hairline px-3 py-2.5"
				data-testid="retention-transcript"
			>
				<div>
					<h3 class="text-sm font-medium text-ink">Keep session transcripts</h3>
					<p class="text-xs text-ink-muted">
						The word-for-word transcript of a recorded session, including what your client said.
						Off by default — it's deleted when you sign.
					</p>
				</div>
				<Switch.Root
					checked={retention.retain_transcript}
					onCheckedChange={(v) => updateRetention({ retain_transcript: v })}
					disabled={retentionSaving}
					aria-label="Keep session transcripts after signing"
					class="relative h-5 w-9 shrink-0 rounded-full bg-hairline transition-colors data-[state=checked]:bg-sage disabled:opacity-50"
				>
					<Switch.Thumb
						class="block h-4 w-4 translate-x-0.5 rounded-full bg-panel shadow transition-transform data-[state=checked]:translate-x-[18px]"
					/>
				</Switch.Root>
			</div>
		{/if}
	</section>

	<section
		class="flex items-center justify-between gap-4 rounded-xl border border-hairline bg-panel p-5"
		data-testid="settings-simple-mode"
	>
		<div>
			<h2 class="text-sm font-medium text-ink">Simple mode</h2>
			<p class="text-xs text-ink-muted">
				Hides the client list and profile panes for a quieter, single-note view.
			</p>
		</div>
		<label class="flex items-center gap-2" data-testid="simple-mode-toggle">
			<Switch.Root
				checked={ui.simpleMode}
				onCheckedChange={(v) => settings.setSimpleMode(v)}
				class="relative h-5 w-9 shrink-0 rounded-full bg-hairline transition-colors data-[state=checked]:bg-sage"
			>
				<Switch.Thumb
					class="block h-4 w-4 translate-x-0.5 rounded-full bg-panel shadow transition-transform data-[state=checked]:translate-x-[18px]"
				/>
			</Switch.Root>
		</label>
	</section>
</div>
