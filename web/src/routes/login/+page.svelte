<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (c) 2026 Tucuxi, Inc. -->

<script lang="ts">
	/**
	 * Sign-in form for the multi-user LAN deployment (sub-project A). Posts
	 * directly to the proxy (`/api/auth/login`, see `hooks.server.ts`),
	 * which forwards the upstream `Set-Cookie` so the session cookie lands in
	 * the browser. On success, `+layout.ts`'s `/api/auth/me` gate will pass
	 * on the next navigation, so this just sends the browser home.
	 */
	import { goto } from '$app/navigation';

	let username = $state('');
	let password = $state('');
	let error = $state('');
	let busy = $state(false);

	async function submit(e: Event) {
		e.preventDefault();
		error = '';
		busy = true;
		try {
			const r = await fetch('/api/auth/login', {
				method: 'POST',
				headers: { 'content-type': 'application/json' },
				body: JSON.stringify({ username, password })
			});
			if (r.ok) {
				await goto('/');
			} else {
				error = 'Invalid username or password.';
			}
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>Sign in — TherapyNotes</title>
</svelte:head>

<div class="flex min-h-dvh flex-col items-center justify-center gap-4 bg-paper px-6 text-ink">
	<form
		onsubmit={submit}
		class="flex w-full max-w-sm flex-col gap-4 rounded-xl border border-hairline bg-panel p-6"
		data-testid="login-form"
	>
		<h1 class="font-display text-xl font-medium">Sign in</h1>
		<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
			Username
			<input
				type="text"
				required
				autocomplete="username"
				bind:value={username}
				class="rounded border border-hairline bg-paper px-2 py-1.5 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-sage"
				data-testid="login-username"
			/>
		</label>
		<label class="flex flex-col gap-1 text-xs font-medium text-ink-muted">
			Password
			<input
				type="password"
				required
				autocomplete="current-password"
				bind:value={password}
				class="rounded border border-hairline bg-paper px-2 py-1.5 text-sm text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-sage"
				data-testid="login-password"
			/>
		</label>
		{#if error}
			<p class="text-xs text-terracotta" role="alert">{error}</p>
		{/if}
		<button
			type="submit"
			disabled={busy}
			class="mt-1 flex items-center justify-center gap-1.5 rounded-md bg-sage px-4 py-2 text-sm font-medium text-panel transition-colors hover:bg-sage-dark disabled:opacity-60"
			data-testid="login-submit"
		>
			Sign in
		</button>
	</form>
	<a
		href="/about"
		class="text-xs text-ink-faint underline decoration-dotted hover:text-sage"
		data-testid="login-about-link"
	>
		How your data is protected
	</a>
</div>
