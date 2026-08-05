// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * Why a node's grounding quote is gone, in her words.
 *
 * One home for four render surfaces (Mindmap, ClientMindmap, MindmapGraph, SessionPrep): slice 1
 * shipped the same "deleted when you signed" sentence copy-pasted across all of them. The moment
 * delete-on-demand existed (this slice), that sentence became conditionally false in four places
 * at once — a quote can now be destroyed weeks after signing, not only at sign time.
 *
 * Mirrors `app.schemas.SourceAbsence` (services/api/app/schemas.py) exactly: deliberately coarse,
 * `deleted` or `unknown`, never which act or when. A node's groundings can span sessions (a
 * confirmed reinforcement adds a grounding from a LATER session), so once every grounding is
 * purged nothing on the node records which session's purge removed the last one — naming a
 * specific act or date here could misattribute both on a multi-session node. The precise act and
 * date remain available on that note's own Source material panel, where the attribution is
 * reliable (it reads the stamp for the one activity it is showing, not a multi-session
 * aggregate). `unknown` deliberately makes NO claim about what happened — grey, never a guess.
 */
export interface SourceAbsence {
	reason: 'deleted' | 'unknown';
}

export function absenceCopy(a: SourceAbsence | null | undefined): string {
	switch (a?.reason) {
		case 'deleted':
			return 'The material this was drawn from has been deleted.';
		default:
			return 'The text this was drawn from is no longer stored.';
	}
}

/** The short on-card marker (MindmapGraph's inline SVG glyph). Deliberately reason-free: a card
 * has no room to be accurate about why. */
export const ABSENCE_GLYPH = 'no source text';
