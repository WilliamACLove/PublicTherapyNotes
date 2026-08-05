// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

import type { Component } from 'svelte';
import AboutDoc from './AboutDoc.svelte';
import HowItWorks from './HowItWorks.svelte';
import HowDataProtected from './HowDataProtected.svelte';
import Faq from './Faq.svelte';
import HowDoI from './HowDoI.svelte';

export interface AboutDocMeta {
	slug: string;
	title: string;
	component: Component;
}

// Display order: About · How it works · How your data is protected · FAQ · How do I.
export const DOCS: AboutDocMeta[] = [
	{ slug: 'about', title: 'About', component: AboutDoc },
	{ slug: 'how-it-works', title: 'How it works', component: HowItWorks },
	{ slug: 'privacy', title: 'How your data is protected', component: HowDataProtected },
	{ slug: 'faq', title: 'FAQ', component: Faq },
	{ slug: 'how-do-i', title: 'How do I…', component: HowDoI }
];
