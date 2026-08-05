// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (c) 2026 Tucuxi, Inc.

/**
 * Bundled, offline ICD-10-CM diagnosis-code lookup for the "Diagnosis codes"
 * tool. A curated subset of the common mental/behavioral-health codes (ICD-10-CM
 * Chapter 5 F-codes + common psychosocial Z-codes) — NOT the full ~70k set.
 *
 * ICD-10-CM is US-government public domain (CDC / NCHS), so descriptions ship
 * verbatim. Bundling means the app needs no external API and works fully offline
 * — at a currency cost: this is a snapshot as of ICD10_SOURCE.compiledOn. The UI
 * surfaces that provenance so currency is the clinician's informed call.
 *
 * ACCURACY: every code + description in this file was verified on
 * ICD10_SOURCE.compiledOn against the NLM Clinical Tables ICD-10-CM API
 * (clinicaltables.nlm.nih.gov, an NIH/NLM service mirroring the official
 * CDC/NCHS release) — all 124 codes are valid billable ICD-10-CM codes and the
 * descriptions are the official text (see scripts/verify_icd10 provenance in the
 * commit). What remains a human judgment (not a data-accuracy claim): whether
 * this CURATED SELECTION covers a given practice's needs, and re-verifying when
 * ICD-10-CM updates (annually, Oct 1). See
 * docs/superpowers/specs/2026-07-16-icd10-diagnosis-lookup-design.md §6.
 */

export interface Icd10Code {
	code: string;
	description: string;
	category: string;
}

export interface Icd10Source {
	codeSet: string;
	maintainer: string;
	publicDomain: boolean;
	edition: string;
	compiledOn: string; // ISO date (YYYY-MM-DD) — the day the list was verified
	verifiedVia: string;
	updateSchedule: string;
	sourceUrl: string;
}

export const ICD10_SOURCE: Icd10Source = {
	codeSet: 'ICD-10-CM',
	maintainer: 'U.S. CDC / NCHS',
	publicDomain: true,
	edition: 'FY2026',
	compiledOn: '2026-07-16',
	verifiedVia: 'NLM Clinical Tables ICD-10-CM API (NIH/NLM)',
	updateSchedule: 'Updated annually, effective October 1 (with occasional April 1 additions).',
	sourceUrl: 'https://www.cdc.gov/nchs/icd/icd-10-cm/'
};

export const ICD10_CODES: Icd10Code[] = [
	// Anxiety (F40–F41)
	{ code: 'F40.00', description: 'Agoraphobia, unspecified', category: 'Anxiety' },
	{ code: 'F40.10', description: 'Social phobia, unspecified', category: 'Anxiety' },
	{ code: 'F40.11', description: 'Social phobia, generalized', category: 'Anxiety' },
	{ code: 'F40.9', description: 'Phobic anxiety disorder, unspecified', category: 'Anxiety' },
	{ code: 'F41.0', description: 'Panic disorder [episodic paroxysmal anxiety]', category: 'Anxiety' },
	{ code: 'F41.1', description: 'Generalized anxiety disorder', category: 'Anxiety' },
	{ code: 'F41.3', description: 'Other mixed anxiety disorders', category: 'Anxiety' },
	{ code: 'F41.8', description: 'Other specified anxiety disorders', category: 'Anxiety' },
	{ code: 'F41.9', description: 'Anxiety disorder, unspecified', category: 'Anxiety' },
	// Obsessive-compulsive & related (F42)
	{ code: 'F42.2', description: 'Mixed obsessional thoughts and acts', category: 'Obsessive-compulsive' },
	{ code: 'F42.3', description: 'Hoarding disorder', category: 'Obsessive-compulsive' },
	{ code: 'F42.4', description: 'Excoriation (skin-picking) disorder', category: 'Obsessive-compulsive' },
	{ code: 'F42.8', description: 'Other obsessive-compulsive disorder', category: 'Obsessive-compulsive' },
	{ code: 'F42.9', description: 'Obsessive-compulsive disorder, unspecified', category: 'Obsessive-compulsive' },
	// Trauma- & stressor-related (F43)
	{ code: 'F43.0', description: 'Acute stress reaction', category: 'Trauma & stressor-related' },
	{ code: 'F43.10', description: 'Post-traumatic stress disorder, unspecified', category: 'Trauma & stressor-related' },
	{ code: 'F43.11', description: 'Post-traumatic stress disorder, acute', category: 'Trauma & stressor-related' },
	{ code: 'F43.12', description: 'Post-traumatic stress disorder, chronic', category: 'Trauma & stressor-related' },
	{ code: 'F43.20', description: 'Adjustment disorder, unspecified', category: 'Trauma & stressor-related' },
	{ code: 'F43.21', description: 'Adjustment disorder with depressed mood', category: 'Trauma & stressor-related' },
	{ code: 'F43.22', description: 'Adjustment disorder with anxiety', category: 'Trauma & stressor-related' },
	{ code: 'F43.23', description: 'Adjustment disorder with mixed anxiety and depressed mood', category: 'Trauma & stressor-related' },
	{ code: 'F43.24', description: 'Adjustment disorder with disturbance of conduct', category: 'Trauma & stressor-related' },
	{ code: 'F43.25', description: 'Adjustment disorder with mixed disturbance of emotions and conduct', category: 'Trauma & stressor-related' },
	{ code: 'F43.81', description: 'Prolonged grief disorder', category: 'Trauma & stressor-related' },
	{ code: 'F43.89', description: 'Other reactions to severe stress', category: 'Trauma & stressor-related' },
	{ code: 'F43.9', description: 'Reaction to severe stress, unspecified', category: 'Trauma & stressor-related' },
	// Depressive (F32–F34)
	{ code: 'F32.0', description: 'Major depressive disorder, single episode, mild', category: 'Depressive' },
	{ code: 'F32.1', description: 'Major depressive disorder, single episode, moderate', category: 'Depressive' },
	{ code: 'F32.2', description: 'Major depressive disorder, single episode, severe without psychotic features', category: 'Depressive' },
	{ code: 'F32.3', description: 'Major depressive disorder, single episode, severe with psychotic features', category: 'Depressive' },
	{ code: 'F32.4', description: 'Major depressive disorder, single episode, in partial remission', category: 'Depressive' },
	{ code: 'F32.5', description: 'Major depressive disorder, single episode, in full remission', category: 'Depressive' },
	{ code: 'F32.9', description: 'Major depressive disorder, single episode, unspecified', category: 'Depressive' },
	{ code: 'F33.0', description: 'Major depressive disorder, recurrent, mild', category: 'Depressive' },
	{ code: 'F33.1', description: 'Major depressive disorder, recurrent, moderate', category: 'Depressive' },
	{ code: 'F33.2', description: 'Major depressive disorder, recurrent severe without psychotic features', category: 'Depressive' },
	{ code: 'F33.3', description: 'Major depressive disorder, recurrent, severe with psychotic symptoms', category: 'Depressive' },
	{ code: 'F33.40', description: 'Major depressive disorder, recurrent, in remission, unspecified', category: 'Depressive' },
	{ code: 'F33.41', description: 'Major depressive disorder, recurrent, in partial remission', category: 'Depressive' },
	{ code: 'F33.42', description: 'Major depressive disorder, recurrent, in full remission', category: 'Depressive' },
	{ code: 'F33.9', description: 'Major depressive disorder, recurrent, unspecified', category: 'Depressive' },
	{ code: 'F34.0', description: 'Cyclothymic disorder', category: 'Depressive' },
	{ code: 'F34.1', description: 'Dysthymic disorder', category: 'Depressive' },
	{ code: 'F34.81', description: 'Disruptive mood dysregulation disorder', category: 'Depressive' },
	{ code: 'F34.89', description: 'Other specified persistent mood disorders', category: 'Depressive' },
	{ code: 'F34.9', description: 'Persistent mood [affective] disorder, unspecified', category: 'Depressive' },
	// Bipolar & manic (F30–F31)
	{ code: 'F30.9', description: 'Manic episode, unspecified', category: 'Bipolar & manic' },
	{ code: 'F31.0', description: 'Bipolar disorder, current episode hypomanic', category: 'Bipolar & manic' },
	{ code: 'F31.10', description: 'Bipolar disorder, current episode manic without psychotic features, unspecified', category: 'Bipolar & manic' },
	{ code: 'F31.2', description: 'Bipolar disorder, current episode manic severe with psychotic features', category: 'Bipolar & manic' },
	{ code: 'F31.30', description: 'Bipolar disorder, current episode depressed, mild or moderate severity, unspecified', category: 'Bipolar & manic' },
	{ code: 'F31.4', description: 'Bipolar disorder, current episode depressed, severe, without psychotic features', category: 'Bipolar & manic' },
	{ code: 'F31.5', description: 'Bipolar disorder, current episode depressed, severe, with psychotic features', category: 'Bipolar & manic' },
	{ code: 'F31.60', description: 'Bipolar disorder, current episode mixed, unspecified', category: 'Bipolar & manic' },
	{ code: 'F31.81', description: 'Bipolar II disorder', category: 'Bipolar & manic' },
	{ code: 'F31.89', description: 'Other bipolar disorder', category: 'Bipolar & manic' },
	{ code: 'F31.9', description: 'Bipolar disorder, unspecified', category: 'Bipolar & manic' },
	// Somatic & dissociative (F44–F45)
	{ code: 'F44.81', description: 'Dissociative identity disorder', category: 'Somatic & dissociative' },
	{ code: 'F44.9', description: 'Dissociative and conversion disorder, unspecified', category: 'Somatic & dissociative' },
	{ code: 'F45.1', description: 'Undifferentiated somatoform disorder', category: 'Somatic & dissociative' },
	{ code: 'F45.21', description: 'Hypochondriasis', category: 'Somatic & dissociative' },
	{ code: 'F45.22', description: 'Body dysmorphic disorder', category: 'Somatic & dissociative' },
	{ code: 'F45.9', description: 'Somatoform disorder, unspecified', category: 'Somatic & dissociative' },
	// Eating (F50)
	{ code: 'F50.00', description: 'Anorexia nervosa, unspecified', category: 'Eating' },
	{ code: 'F50.019', description: 'Anorexia nervosa, restricting type, unspecified', category: 'Eating' },
	{ code: 'F50.029', description: 'Anorexia nervosa, binge eating/purging type, unspecified', category: 'Eating' },
	{ code: 'F50.20', description: 'Bulimia nervosa, unspecified', category: 'Eating' },
	{ code: 'F50.819', description: 'Binge eating disorder, unspecified', category: 'Eating' },
	{ code: 'F50.9', description: 'Eating disorder, unspecified', category: 'Eating' },
	// Sleep (F51)
	{ code: 'F51.01', description: 'Primary insomnia', category: 'Sleep' },
	{ code: 'F51.3', description: 'Sleepwalking [somnambulism]', category: 'Sleep' },
	{ code: 'F51.5', description: 'Nightmare disorder', category: 'Sleep' },
	{ code: 'F51.9', description: 'Sleep disorder not due to a substance or known physiological condition, unspecified', category: 'Sleep' },
	// Psychotic (F20–F29)
	{ code: 'F20.9', description: 'Schizophrenia, unspecified', category: 'Psychotic' },
	{ code: 'F22', description: 'Delusional disorders', category: 'Psychotic' },
	{ code: 'F23', description: 'Brief psychotic disorder', category: 'Psychotic' },
	{ code: 'F25.0', description: 'Schizoaffective disorder, bipolar type', category: 'Psychotic' },
	{ code: 'F25.1', description: 'Schizoaffective disorder, depressive type', category: 'Psychotic' },
	{ code: 'F25.9', description: 'Schizoaffective disorder, unspecified', category: 'Psychotic' },
	{ code: 'F29', description: 'Unspecified psychosis not due to a substance or known physiological condition', category: 'Psychotic' },
	// Neurodevelopmental & childhood-onset (F80–F98)
	{ code: 'F84.0', description: 'Autistic disorder', category: 'Neurodevelopmental' },
	{ code: 'F90.0', description: 'Attention-deficit hyperactivity disorder, predominantly inattentive type', category: 'Neurodevelopmental' },
	{ code: 'F90.1', description: 'Attention-deficit hyperactivity disorder, predominantly hyperactive type', category: 'Neurodevelopmental' },
	{ code: 'F90.2', description: 'Attention-deficit hyperactivity disorder, combined type', category: 'Neurodevelopmental' },
	{ code: 'F90.9', description: 'Attention-deficit hyperactivity disorder, unspecified type', category: 'Neurodevelopmental' },
	{ code: 'F91.3', description: 'Oppositional defiant disorder', category: 'Neurodevelopmental' },
	{ code: 'F91.9', description: 'Conduct disorder, unspecified', category: 'Neurodevelopmental' },
	{ code: 'F94.0', description: 'Selective mutism', category: 'Neurodevelopmental' },
	{ code: 'F95.2', description: "Tourette's disorder", category: 'Neurodevelopmental' },
	// Personality (F60) & impulse-control (F63)
	{ code: 'F60.0', description: 'Paranoid personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.1', description: 'Schizoid personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.2', description: 'Antisocial personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.3', description: 'Borderline personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.4', description: 'Histrionic personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.5', description: 'Obsessive-compulsive personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.6', description: 'Avoidant personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.7', description: 'Dependent personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.81', description: 'Narcissistic personality disorder', category: 'Personality & impulse-control' },
	{ code: 'F60.9', description: 'Personality disorder, unspecified', category: 'Personality & impulse-control' },
	{ code: 'F63.0', description: 'Pathological gambling', category: 'Personality & impulse-control' },
	{ code: 'F63.81', description: 'Intermittent explosive disorder', category: 'Personality & impulse-control' },
	// Substance-related (F10–F19) — common representative subset
	{ code: 'F10.10', description: 'Alcohol abuse, uncomplicated', category: 'Substance-related' },
	{ code: 'F10.20', description: 'Alcohol dependence, uncomplicated', category: 'Substance-related' },
	{ code: 'F11.20', description: 'Opioid dependence, uncomplicated', category: 'Substance-related' },
	{ code: 'F12.10', description: 'Cannabis abuse, uncomplicated', category: 'Substance-related' },
	{ code: 'F12.20', description: 'Cannabis dependence, uncomplicated', category: 'Substance-related' },
	{ code: 'F14.20', description: 'Cocaine dependence, uncomplicated', category: 'Substance-related' },
	{ code: 'F15.20', description: 'Other stimulant dependence, uncomplicated', category: 'Substance-related' },
	{ code: 'F17.200', description: 'Nicotine dependence, unspecified, uncomplicated', category: 'Substance-related' },
	{ code: 'F19.20', description: 'Other psychoactive substance dependence, uncomplicated', category: 'Substance-related' },
	// Psychosocial circumstances (Z-codes)
	{ code: 'Z60.0', description: 'Problems of adjustment to life-cycle transitions', category: 'Psychosocial circumstances' },
	{ code: 'Z60.2', description: 'Problems related to living alone', category: 'Psychosocial circumstances' },
	{ code: 'Z60.4', description: 'Social exclusion and rejection', category: 'Psychosocial circumstances' },
	{ code: 'Z62.820', description: 'Parent-biological child conflict', category: 'Psychosocial circumstances' },
	{ code: 'Z62.891', description: 'Sibling rivalry', category: 'Psychosocial circumstances' },
	{ code: 'Z63.0', description: 'Problems in relationship with spouse or partner', category: 'Psychosocial circumstances' },
	{ code: 'Z63.4', description: 'Disappearance and death of family member', category: 'Psychosocial circumstances' },
	{ code: 'Z63.5', description: 'Disruption of family by separation and divorce', category: 'Psychosocial circumstances' },
	{ code: 'Z63.72', description: 'Alcoholism and drug addiction in family', category: 'Psychosocial circumstances' },
	{ code: 'Z65.4', description: 'Victim of crime and terrorism', category: 'Psychosocial circumstances' },
	{ code: 'Z65.8', description: 'Other specified problems related to psychosocial circumstances', category: 'Psychosocial circumstances' },
	{ code: 'Z91.51', description: 'Personal history of suicidal behavior', category: 'Psychosocial circumstances' },
	{ code: 'Z91.52', description: 'Personal history of nonsuicidal self-harm', category: 'Psychosocial circumstances' }
];

/**
 * Filter the bundled codes for the lookup UI. Case-insensitive; a row matches
 * when its code starts with the query (a typed dot is tolerated) OR its
 * description contains the query. A blank query returns [] (the UI shows a
 * "type to search" hint rather than dumping the whole list). Results are capped.
 */
export function searchIcd10(query: string, limit = 50): Icd10Code[] {
	const q = query.trim().toLowerCase();
	if (!q) return [];
	const codeQ = q.replace(/\./g, '');
	const out: Icd10Code[] = [];
	for (const c of ICD10_CODES) {
		const codeNorm = c.code.toLowerCase().replace(/\./g, '');
		if (codeNorm.startsWith(codeQ) || c.description.toLowerCase().includes(q)) {
			out.push(c);
			if (out.length >= limit) break;
		}
	}
	return out;
}
