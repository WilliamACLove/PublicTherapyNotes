# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Therapist-controlled session-source retention — the ONLY home for these rules.

Design: docs/superpowers/specs/2026-07-24-session-source-retention-design.md

The therapist chooses, per source kind, whether the material that produced a note survives
sign. Her own typed/dictated capture and the client's verbatim transcript are not morally
equivalent, so each has its own control (D3). The preference resolves over three levels —
activity -> client -> app_user — with NULL meaning "inherit" (D4).

If a retention rule appears anywhere outside this module, that is a defect: the UI must never
be able to display a preference the server would not act on.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.generation.context import _normalize_for_match
from app.models import (
    Activity,
    Client,
    MindmapNodeGrounding,
    MindmapReinforcement,
    SafetyDetection,
    SafetyFeedback,
    SessionRecording,
    TranscriptSegment,
    User,
)


@dataclass(frozen=True)
class RetentionDecision:
    """What survives sign for one activity. True = keep it."""

    therapist_source: bool
    transcript: bool


SOURCE_KINDS = ("therapist_source", "transcript")

#: Outcomes that name a destruction event, and therefore carry a date. `kept` and
#: `never_existed` name no event: showing a date beside material that is still there would
#: read as a deletion that never happened.
DESTRUCTION_OUTCOMES = ("purged_at_sign", "deleted_on_demand", "discarded_at_review")


def stamp_retention(
    activity: Activity, source: str, outcome: str, *, at: datetime | None = None
) -> None:
    """Record what actually happened to `source` on `activity` (spec §4).

    This is the ONLY writer of `provenance["retention"]`. It lives here, beside the purges,
    because the record of what a retention rule did belongs with the rule — the module
    docstring's single-home condition covers it.

    `Activity.provenance` is an EncryptedJSON column: SQLAlchemy does NOT track in-place
    mutation of the nested dict, so every level is rebuilt and reassigned. Mutating in place
    would pass in-process and persist nothing.
    """
    if source not in SOURCE_KINDS:
        raise ValueError(f"unknown source kind: {source}")
    entry: dict[str, str | None] = {"outcome": outcome, "at": None}
    if outcome in DESTRUCTION_OUTCOMES:
        entry["at"] = (at or datetime.now(UTC)).isoformat()
    prov = dict(activity.provenance or {})
    retention = dict(prov.get("retention") or {})
    retention[source] = entry
    prov["retention"] = retention
    activity.provenance = prov


def retention_stamp(activity: Activity, source: str) -> dict | None:
    """The recorded outcome for `source`, or None when nothing was ever recorded.

    None is a first-class answer: every note signed before slice 2 has no stamp, and the
    panel renders that as an explicit no-record state rather than guessing (spec §4.5).
    """
    return ((activity.provenance or {}).get("retention") or {}).get(source)


def source_absence(db: Session, source_activity_id: uuid.UUID | None) -> dict | None:
    """Why a mindmap node's grounding quote is gone — deliberately coarse: `{"reason": "deleted"}`
    or `{"reason": "unknown"}`, never which act or when.

    `source_activity_id` here is the node's CREATING activity, but a node's groundings are not
    confined to it: `patch_mindmap_reinforcement` confirms reinforcements from LATER sessions,
    adding groundings whose `source_activity_id` points at whichever activity produced that
    reinforcement. Once every grounding is purged, nothing on the node records which session's
    purge removed the LAST surviving quote — `session_count` can't help either, since it is
    computed from the surviving groundings, which are exactly what's gone. Reporting the
    creating activity's own stamp (an earlier version of this function did) can therefore name
    the wrong act and the wrong date: created in a session she chose not to keep
    (`purged_at_sign`), later reinforced from one she deleted by hand (`deleted_on_demand`) —
    the node would report the creating session's stamp as if it were the one that mattered. A
    confidently false why-and-when is exactly the defect class this slice exists to prevent, so
    the contract is collapsed until it is unrepresentable: any destruction stamp — on the
    creating activity, either source kind, regardless of *which* one or *when* — is reported as
    the same undifferentiated "deleted". The precise act and date remain available where the
    attribution IS reliable: the note's own Source material panel (`source_view`), which reads
    the stamp for the ONE activity it is showing, not a multi-session aggregate.
    """
    if source_activity_id is None:
        return {"reason": "unknown"}
    activity = db.get(Activity, source_activity_id)
    if activity is None:
        return {"reason": "unknown"}
    any_destroyed = any(
        (stamp := retention_stamp(activity, source)) and stamp.get("outcome") in DESTRUCTION_OUTCOMES
        for source in SOURCE_KINDS
    )
    return {"reason": "deleted"} if any_destroyed else {"reason": "unknown"}


def has_therapist_text(activity: Activity) -> bool:
    """True iff `activity.inputs["text"]` holds real (non-whitespace) content.

    The single source of truth for "is there a capture to act on" (2026-07-28 review, Finding
    3/6). Before this helper, three call sites each re-derived the same fact slightly
    differently: `source_view` used bare truthiness of the raw string (so a whitespace-only
    capture — "   " — read as `present: True` with a delete button that dead-ended in this
    route's own 409), while `sign()`'s `therapist_text_present` and the delete route's
    precondition both `.strip()`ed it. All three now call this one function, so a
    whitespace-only capture reads `present: False` everywhere at once and never offers a
    delete it would refuse.
    """
    return bool(((activity.inputs or {}).get("text") or "").strip())


def amend_checkable(activity: Activity) -> bool:
    """True iff an amendment of `activity` can be verified against the material the note was
    written from (spec 2026-07-31 §3).

    Single home for this rule, per this module's docstring: the notice the UI shows BEFORE she
    amends and the stamp `amend` writes AFTERWARDS must be the same answer, or the product
    promises a check it does not perform.

    `transcript_derived` disqualifies even when the transcript was KEPT: `amend` never joins a
    retained transcript into its verification corpus (a pre-existing gap, tracked in
    docs/DEFERRED-WORK.md). This slice does not close that gap — it makes it visible. Silently
    treating a kept transcript as checkable would tell a therapist who kept it *specifically* so
    amendments could be checked exactly the opposite of the truth.
    """
    return has_therapist_text(activity) and not activity.transcript_derived


def resolve_retention(
    *,
    activity_therapist: bool | None,
    activity_transcript: bool | None,
    client_therapist: bool | None,
    client_transcript: bool | None,
    user_therapist: bool,
    user_transcript: bool,
) -> RetentionDecision:
    """First non-None of activity -> client -> user, per source. Pure; no DB access."""

    def pick(activity: bool | None, client: bool | None, user: bool) -> bool:
        for level in (activity, client):
            if level is not None:
                return level
        return user

    return RetentionDecision(
        therapist_source=pick(activity_therapist, client_therapist, user_therapist),
        transcript=pick(activity_transcript, client_transcript, user_transcript),
    )


def decision_for(db: Session, activity: Activity) -> RetentionDecision:
    """Resolve the decision for `activity`, loading its client and that client's owner.

    The owner is the authority for the workspace default: `Client.owner_id` is exclusive
    (per-user data scoping, sub-project B), so a client has exactly one workspace.
    """
    client = db.get(Client, activity.client_id)
    user = db.get(User, client.owner_id)
    return resolve_retention(
        activity_therapist=activity.retain_therapist_source,
        activity_transcript=activity.retain_transcript,
        client_therapist=client.retain_therapist_source,
        client_transcript=client.retain_transcript,
        user_therapist=user.retain_therapist_source,
        user_transcript=user.retain_transcript,
    )


def _parent_map(db: Session, client_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
    """`{amendment_id: amended_id}` for one client — the amendment edges, resolved in Python.

    `Activity.provenance` is an EncryptedJSON column — it CANNOT be filtered in SQL (the stored
    bytes are ciphertext), so `amends_id` is read row by row. `Activity.client_id` is a plain FK,
    so that filter is a real SQL filter and bounds the working set to one client's notes.
    """
    parent_of: dict[uuid.UUID, uuid.UUID] = {}
    for row in db.scalars(select(Activity).where(Activity.client_id == client_id)):
        amends = (row.provenance or {}).get("amends_id")
        if not amends:
            continue
        try:
            parent_of[row.id] = uuid.UUID(str(amends))
        except ValueError:
            # A single corrupted provenance value must not break chain resolution (and
            # therefore purge, or the roll-up's note count) for every other note this client has.
            continue
    return parent_of


def _root_of(activity_id: uuid.UUID, parent_of: dict[uuid.UUID, uuid.UUID]) -> uuid.UUID:
    """The first version of the note `activity_id` belongs to. Cycle-safe."""
    root = activity_id
    seen = {root}
    while root in parent_of and parent_of[root] not in seen:
        root = parent_of[root]
        seen.add(root)
    return root


def chain_activity_ids(db: Session, activity: Activity) -> list[uuid.UUID]:
    """Every activity id in `activity`'s amendment chain, including `activity` itself.

    Trap A (spec §5): `amend` copies `inputs=src.inputs` onto the new draft, so a chain holds
    one copy of the capture PER ROW. Purging a single row while siblings keep a copy would be
    a false delete, so every purge operates on the whole chain.
    """
    parent_of = _parent_map(db, activity.client_id)
    children_of: dict[uuid.UUID, list[uuid.UUID]] = {}
    for child, parent in parent_of.items():
        children_of.setdefault(parent, []).append(child)

    # Climb to the root, then collect the whole tree beneath it.
    root = _root_of(activity.id, parent_of)

    ordered: list[uuid.UUID] = []
    stack = [root]
    seen: set[uuid.UUID] = set()
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        ordered.append(current)
        stack.extend(children_of.get(current, []))
    return ordered


def purge_orphan_source_feedback(db: Session, activity_ids: list[uuid.UUID]) -> None:
    """Delete `under_call` SafetyFeedback rows for these activities (trap B, spec §5).

    An `under_call` row's `span_text` is a statement the therapist flagged as missed — text
    taken FROM THE SOURCE. Unlike `over_call` rows (whose `detection_id` is ondelete=CASCADE
    precisely so the PHI snapshot dies with its detection, models.py:137-140), `under_call`
    rows carry `detection_id = NULL` and cascade only from `activity_id`, so purging
    SafetyDetection rows does not reach them.

    Deleting them costs some maintainer-review signal. The table's own stated principle is
    "no orphaned PHI", and a feedback corpus outliving the source it describes is retention
    the therapist never agreed to.
    """
    if not activity_ids:
        return
    for row in db.scalars(
        select(SafetyFeedback)
        .where(SafetyFeedback.activity_id.in_(activity_ids))
        .where(SafetyFeedback.kind == "under_call")
    ):
        db.delete(row)


def purge_mindmap_quotes_not_in_final_content(db: Session, activity_ids: list[uuid.UUID]) -> None:
    """Delete mindmap grounding/reinforcement quotes that are no longer verbatim in `final_content`
    (a fifth residue site, spec §5 addendum).

    `generate_mindmap` (mindmap_routes.py) is allowed to ground on a DRAFT — it uses
    `activity.final_content or activity.ai_draft`. If the therapist later edits a passage OUT
    of the signed `final_content`, the quote already persisted in `MindmapNodeGrounding` /
    `MindmapReinforcement` would otherwise survive `purge_therapist_source` nulling `ai_draft`:
    a verbatim fragment of exactly the material she edited away, still rendered in the mindmap
    UI after sign.

    Surgical, not blanket: a quote is purged only when it is NOT a normalized substring of the
    activity's own surviving `final_content` — the same containment test `verify_deterministic`
    uses (app/generation/verification.py). Both modules import `_normalize_for_match` from where
    it actually lives, `app/generation/context.py`, across the module boundary. Quotes that still
    match `final_content` are the therapist's curated, signed
    mindmap work; a blanket delete would destroy work she never asked to lose. An activity with
    no surviving note text (neither final_content nor ai_draft) cannot ground anything, so all
    of its quotes are purged.

    Deleting a grounding or reinforcement row never deletes its node: `node_id` /
    `target_node_id` are the FK *from* the quote row *to* `mindmap_node` (cascading
    node -> quote on node deletion, never the reverse), so the node and its confirmed
    label/category/state are untouched — only the now-unverifiable quote goes.
    """
    if not activity_ids:
        return
    for a in db.scalars(select(Activity).where(Activity.id.in_(activity_ids))):
        # `final_content or ai_draft` — the same expression `generate_mindmap` grounds on
        # (mindmap_routes.py). Testing `final_content` alone treated a DRAFT as grounding
        # nothing, so every quote on it was purged; with the 2026-08-01 draft-scoped delete
        # keeping the working note, that would have destroyed curated mindmap work over a
        # deleted capture. Byte-identical on every pre-existing path: `purge_therapist_source`
        # nulls `ai_draft` BEFORE calling this, so the `or` collapses to `final_content` there
        # (pinned by test_the_signed_path_still_purges_every_grounding).
        surviving = a.final_content or a.ai_draft
        final_norm = _normalize_for_match(surviving) if surviving else None
        for grounding in db.scalars(
            select(MindmapNodeGrounding).where(MindmapNodeGrounding.source_activity_id == a.id)
        ):
            if final_norm is None or _normalize_for_match(grounding.quote) not in final_norm:
                db.delete(grounding)
        for reinforcement in db.scalars(
            select(MindmapReinforcement).where(MindmapReinforcement.source_activity_id == a.id)
        ):
            if final_norm is None or _normalize_for_match(reinforcement.quote) not in final_norm:
                db.delete(reinforcement)


def purge_transcript_source(db: Session, activity: Activity, *, outcome: str) -> None:
    """Destroy `activity`'s transcript-derived residue (spec §4, C-1) — the transcript-side twin
    of `purge_therapist_source`.

    `outcome` is the stamp this purge records — `purged_at_sign` from sign(), `deleted_on_demand`
    from the delete endpoints. It is required, not defaulted, so every destruction site states
    which event it is.

    A no-op when `activity` is not `transcript_derived` (typed-only notes are byte-unchanged).
    Otherwise removes, on `activity` ALONE:
      - `in_note=False` SafetyDetection rows   verbatim transcript excerpts NOT in the note
      - `ai_draft`                             generated from the transcript; may hold content
                                               the clinician edited OUT of the signed note
      - mindmap quotes no longer verbatim in `final_content` — see
        `purge_mindmap_quotes_not_in_final_content`, scoped to THIS activity only (see below)

    `in_note=True` detections are KEPT: they are the note's own acknowledged safety record.

    Deliberately activity-scoped, NOT chain-scoped like `purge_therapist_source`: each activity
    in an amendment chain carries its OWN `transcript_derived` flag, its OWN `ai_draft`, and its
    OWN mindmap quotes, and was (or will be) signed under its OWN resolved decision at ITS OWN
    sign. If this purge climbed the whole chain, flipping `retain_transcript` off before signing
    an amendment would retroactively destroy a PARENT activity's transcript material she
    deliberately chose to KEEP at its own, earlier sign — an effect spec §6 forbids (a
    preference change governs future signs only, never past ones). `purge_therapist_source`
    chain-scopes because `amend` duplicates the raw capture onto every row with no per-row
    decision of its own (trap A); the transcript side has no equivalent duplication to correct
    for, so there is nothing to reach beyond this one activity.

    Caller is responsible for the `SessionRecording` itself (deleting it is entangled with the
    unapproved-recording 409 guard, a route concern, not a retention rule).
    """
    # Below the transcript_derived guard, deliberately — the same principle `purge_therapist_source`
    # applies per row: only an act that really destroyed something may record it. The two express it
    # differently because the fact each can check differs. This side has an explicit flag
    # (`approve_recording` sets `transcript_derived` one-way), so one guard answers for the whole
    # activity; the therapist side has no such flag and must read the material itself, per row,
    # before mutating it. When this activity was never transcript-derived, this purge is
    # vacuous — nothing on it came from a transcript — and stamping `outcome` anyway would
    # clobber whatever the sign-time record already says, including a `discarded_at_review`
    # stamp `discard_recording` wrote earlier: she made a recording and destroyed it before
    # sign, and record_sign_outcomes' precedence rule (spec §4.3) preserves that stamp
    # specifically by finding it untouched here. Leaving it alone when there is nothing to
    # purge is what makes that preservation possible.
    if not activity.transcript_derived:
        return
    stamp_retention(activity, "transcript", outcome)
    for det in db.scalars(
        select(SafetyDetection)
        .where(SafetyDetection.activity_id == activity.id)
        .where(SafetyDetection.in_note.is_(False))
    ):
        db.delete(det)
    activity.ai_draft = None
    purge_mindmap_quotes_not_in_final_content(db, [activity.id])


def purge_therapist_source(
    db: Session, activity_ids: list[uuid.UUID], *, outcome: str, keep_draft_notes: bool = False
) -> None:
    """Destroy the therapist's own source material across `activity_ids` (spec §5).

    `outcome` is the stamp this purge records — `purged_at_sign` from sign(), `deleted_on_demand`
    from the delete endpoints. It is required, not defaulted, so every destruction site states
    which event it is.

    Removes, per activity:
      - `inputs["text"]`             the capture itself (other inputs keys are preserved)
      - `in_note=False` detections   verbatim SOURCE excerpts that are NOT in the note
      - `ai_draft`                   generated from the capture; may hold material she edited
                                     OUT of the final note. Safe post-sign: sign() guarantees
                                     final_content is set, and the UI uses ai_draft only as a
                                     fallback. KEPT when `keep_draft_notes` and the row has no
                                     `final_content` — there it is the note being drafted, not
                                     residue (2026-08-01 draft-scoped delete).
      - `model_audit`                the raw generation prompt(s) for this row, which embed
                                     the capture VERBATIM (`ORIGINAL SESSION CONTENT:` in
                                     synthesis_prompt) — see below.
      - `under_call` feedback        see purge_orphan_source_feedback
      - mindmap quotes               see purge_mindmap_quotes_not_in_final_content — only
                                     quotes no longer verbatim in final_content go

    `in_note=True` detections are KEPT: they are the note's own acknowledged safety record —
    text that IS in the note she signed.

    `model_audit` (2026-07-28 review, Finding 1): `sign()` never needed to null this here
    because it unconditionally nulls `model_audit` on the activity it is signing — the only
    row in its own chain that can still be a draft. This function has no such guarantee: a
    chain can hold an OPEN draft amendment (the parent signed, the child mid-edit) whose
    `model_audit` still embeds the capture in its stored generation prompt, and
    `GET /activities/{id}/audit` serves `model_audit` for any draft regardless of which
    activity a therapist-source delete was invoked on. Matches `discard_recording`'s reason
    for nulling it (`app/recordings.py`): "otherwise GET .../audit would keep serving session
    content the therapist just destroyed." Nulling it unconditionally here is safe on a
    non-draft row too (get_audit only ever serves it for `status == "draft"`).

    Caller supplies the full amendment chain (see chain_activity_ids).
    """
    if not activity_ids:
        return
    rows = list(db.scalars(select(Activity).where(Activity.id.in_(activity_ids))))
    # Read BEFORE the mutations below, PER ROW: a row's own stamp may only name what happened to
    # that row (see the stamping loop).
    had_text = {a.id: has_therapist_text(a) for a in rows}
    for a in rows:
        if a.inputs and "text" in a.inputs:
            # Rebuild the dict so SQLAlchemy sees the change on this JSON column.
            a.inputs = {k: v for k, v in a.inputs.items() if k != "text"}
        # `a` is already attached to `db` (loaded via db.scalars on this same session), so the
        # attribute mutations above are tracked without an explicit db.add.
        # `ai_draft` is residue ONLY where the note has moved on from it. On a row still being
        # drafted (`final_content` unset) it IS the note, and the 2026-08-01 draft-scoped delete
        # destroys the SOURCE, not the work product. Default False keeps sign() and both
        # on-demand deletes byte-identical: they pass no flag, and every row sign() reaches has
        # `final_content` set by the time it runs anyway.
        if not (keep_draft_notes and not a.final_content):
            a.ai_draft = None
        a.model_audit = None
    for det in db.scalars(
        select(SafetyDetection)
        .where(SafetyDetection.activity_id.in_(activity_ids))
        .where(SafetyDetection.in_note.is_(False))
    ):
        db.delete(det)
    purge_orphan_source_feedback(db, activity_ids)
    purge_mindmap_quotes_not_in_final_content(db, activity_ids)
    # Stamp exactly the rows this call actually destroyed something on — PER ROW, from the
    # pre-mutation reading above (2026-07-30 review, R1/R2).
    #
    # Chain-wide stamping is still the guarantee it was for every chain THIS PRODUCT can build:
    # `amend` copies `inputs` onto the new row (trap A) and no UI path ever writes `inputs` on an
    # existing amendment draft, so a chain's rows hold the same copy — a purge that finds text
    # finds it on all of them and stamps all of them, byte-identical to the unconditional version,
    # and no version is left unstamped beside siblings that name the same deletion.
    #
    # That is a BOUND, not an absolute (2026-07-30 verification). `PUT /v1/activities/{id}` accepts
    # `inputs` on any draft, and nothing in the UI calls it that way (`updateActivityInputs` fires
    # only on a fresh recording activity) — but an API caller can use it to desynchronise one row
    # of a chain from its siblings. A chain in that state can end up with a row left unstamped, or
    # holding a stale `never_existed`, next to a sibling that names the deletion. That is the price
    # of the rule below, and it is the right trade: the alternative is stamping rows this call
    # destroyed nothing on, which writes a destruction that did not happen onto the row that did
    # not have it — exactly the R1/R2 defects, and reachable from a button.
    #
    # What it stops doing is stamping rows it did NOT destroy anything on. Two ways that happened,
    # both reachable from the UI: bulk delete passes the UNION of every chain for the client in
    # one call, so while any one note still held a capture, notes whose capture never existed (any
    # ambient recording — `inputs["text"]` is "") or was purged at their own sign, or was deleted
    # weeks ago, all got restamped `deleted_on_demand` with today's date; and signing an amendment
    # under retain=false fired a purge over a chain with no text anywhere, inventing
    # `purged_at_sign` on a parent whose true record was `never_existed`. Both produced a stored
    # record of a destruction that did not happen, on the row that did not have it.
    #
    # A row this purge did not touch keeps whatever it already says — including nothing. That is
    # correct in both directions: its own sign (or its own later delete) is what stamps it, and
    # `record_sign_outcomes` gives the row being signed `never_existed` when there was nothing
    # there. Only the act that really happened may write the record of it.
    for a in rows:
        if had_text.get(a.id):
            stamp_retention(a, "therapist_source", outcome)


def inherited_retention(src: Activity) -> dict:
    """The `retention` provenance an amendment must carry over from the note it amends — `{}`
    when there is nothing to carry (2026-07-29 review, Critical 2).

    `amend` copies `inputs` (trap A) but builds a FRESH provenance dict, so an amendment created
    AFTER its parent's therapist source was destroyed started life with no stamp at all. At its
    own sign `therapist_text_present` is False and no prior stamp exists, so
    `record_sign_outcomes` concluded `never_existed` — "Nothing was typed or dictated for this
    note" rendered on version 2 while version 1 says "You deleted this on <date>". Two versions
    of one note contradicting each other about the same material, with the false one erasing a
    destruction the therapist performed.

    The design spec's §4.4 rule that "a stamp never leaks onto an amendment" is right for the
    TRANSCRIPT (a recording binds to the one version that made it, so the parent's transcript
    history says nothing about the amendment) and wrong for therapist source, which `amend`
    duplicates and whose history the amendment therefore inherits by construction. So: this
    source kind only.

    Only DESTRUCTION outcomes are carried. `kept` / `never_existed` are statements about what a
    SIGN decided, and the amendment has not been signed yet — inheriting one would put a
    sign-time claim on a draft. A destruction is different: it is a fact about material that no
    longer exists anywhere in the chain, which is exactly as true of the amendment as of its
    parent. The original timestamp comes with it, unchanged: the amendment did not cause that
    deletion and must not appear to.
    """
    stamp = retention_stamp(src, "therapist_source")
    if not stamp or stamp.get("outcome") not in DESTRUCTION_OUTCOMES:
        return {}
    return {"retention": {"therapist_source": dict(stamp)}}


def source_view(db: Session, activity: Activity) -> dict:
    """Assemble the per-note source view (spec §5).

    Built here, not in the route, for the same reason the purges are: the panel must never be
    able to display a state the server would not act on. Presence is read from disk;
    `retention_stamp` only ever supplies the REASON for an absence.

    Scope is returned rather than hardcoded in the component so the asymmetry has exactly one
    source of truth, next to the purges that create it: therapist material is duplicated onto
    every chain row (trap A) so its purge is chain-scoped; a recording binds to one activity.
    """
    chain = chain_activity_ids(db, activity)
    position = chain.index(activity.id) + 1

    # `present` uses has_therapist_text (real content, not bare truthiness) so a whitespace-only
    # capture never renders `present: True` with a delete control that would 409 (Finding 3).
    present = has_therapist_text(activity)
    text = (activity.inputs or {}).get("text") if present else None
    therapist_stamp = retention_stamp(activity, "therapist_source") or {}

    rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity.id))
    segments = []
    if rec is not None:
        segments = [
            {"text": s.text, "corrected": s.edited_at is not None}
            for s in db.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.recording_id == rec.id)
                .order_by(TranscriptSegment.seq)
            )
            if s.text
        ]
    held = [
        i + 1
        for i, aid in enumerate(chain)
        if db.scalar(select(SessionRecording).where(SessionRecording.activity_id == aid)) is not None
    ]
    transcript_stamp = retention_stamp(activity, "transcript") or {}

    return {
        "chain": {"position": position, "length": len(chain)},
        "therapist_source": {
            "present": present,
            "outcome": therapist_stamp.get("outcome"),
            "at": therapist_stamp.get("at"),
            "scope": "chain",
            "text": text,
            "override": activity.retain_therapist_source,
        },
        "transcript": {
            "present": rec is not None,
            "outcome": transcript_stamp.get("outcome"),
            "at": transcript_stamp.get("at"),
            "scope": "activity",
            "segments": segments,
            "held_by_versions": held,
            "override": activity.retain_transcript,
        },
    }


def completed_activities(db: Session, client_id: uuid.UUID) -> list[Activity]:
    """This client's signed and amended activities — the eligible set for the roll-up and for
    bulk delete's per-kind scan. Drafts are excluded here: a draft's source is still feeding
    generation, verification and the safety scan, and is not something she has chosen to keep.

    The single home for this selection (module docstring's single-home condition): before this
    helper, the identical query was written out separately in `client_source_summary` and in
    `clients.py`'s bulk-delete route — if the eligible-status set ever changed, it would have
    had to change in two places, and the retention rules module docstring calls that kind of
    drift a defect wherever it appears outside this file, let alone duplicated within it.
    """
    return list(
        db.scalars(
            select(Activity)
            .where(Activity.client_id == client_id)
            .where(Activity.status.in_(("signed", "amended")))
        )
    )


def client_source_summary(db: Session, client_id: uuid.UUID) -> dict:
    """How many of this client's completed NOTES still hold each source kind.

    Counts come from PRESENCE on disk, never from a stamp — which keeps the roll-up correct on
    notes signed before the stamp existed. Drafts are excluded: a draft's source is still
    feeding generation and is not something she has chosen to keep. (The UI says so beside the
    numbers: a draft holding a capture is invisible here by design, not by accident.)

    One NOTE, not one row (2026-07-29 review, Minor 4): an amended note is several
    signed/amended activities, and counting rows made a note amended twice read "kept on 3 of 3
    notes" — over-counting what a therapist calls a note, and inflating the blast radius the
    bulk-delete confirmation quotes back to her. Rows are folded onto their amendment root
    (`_root_of`), and a note counts as still holding a source kind when ANY of its versions
    does: for therapist material every version carries the same copy (trap A), and for a
    transcript exactly one version holds the recording, which the note as a whole therefore
    still has.

    `inputs` is encrypted, so no SQL predicate is possible and the scan runs in Python. It is
    bounded to one client by a real SQL filter on the plain `client_id` FK, the same way
    chain_activity_ids is.
    """
    rows = completed_activities(db, client_id)
    parent_of = _parent_map(db, client_id)
    notes: dict[uuid.UUID, dict[str, bool]] = {}
    for a in rows:
        holds = notes.setdefault(
            _root_of(a.id, parent_of), {"therapist_source": False, "transcript": False}
        )
        if has_therapist_text(a):
            holds["therapist_source"] = True
        if db.scalar(select(SessionRecording).where(SessionRecording.activity_id == a.id)):
            holds["transcript"] = True
    return {
        kind: {
            "kept": sum(1 for holds in notes.values() if holds[kind]),
            "total": len(notes),
        }
        for kind in SOURCE_KINDS
    }


def record_sign_outcomes(
    activity: Activity,
    decision: RetentionDecision,
    *,
    therapist_text_present: bool,
    had_own_recording: bool,
    prior_transcript_stamp: dict | None,
    prior_therapist_stamp: dict | None,
) -> None:
    """Stamp the outcomes the purges cannot know, and correct the ones they get wrong.

    Runs AFTER both purges, with presence — AND `prior_transcript_stamp` / `prior_therapist_stamp`
    — captured BEFORE them. A purge stamps the event it performed; it cannot tell a real
    destruction from a vacuous one. Four cases need correcting; each would otherwise claim a
    deletion that did not happen, erase a real one, or leave no record where a true one belongs:

      - a note with no typed capture at all: neither purge will stamp this row — since the
        2026-07-30 review `purge_therapist_source` stamps only the rows it actually emptied — so
        the row would leave sign carrying NO therapist_source stamp. An absent stamp is not a
        neutral state: the panel renders it as the pre-slice-2 "signed before this panel existed,
        so there is no record" sentence, which is false about a note signed today. This branch is
        therefore the ONLY writer of `never_existed` — the positive statement that nothing was ever
        captured here, as distinct from "we don't know".
      - this row's therapist source was ALREADY destroyed before this sign, by an event this
        sign did not cause (2026-07-28 review Finding 2; generalized 2026-07-29 review, Critical
        2). Two ways in: a chain-wide `deleted_on_demand` delete emptied this row's
        `inputs["text"]` while it was still an open draft amendment of the signed row the delete
        was invoked on (`purge_therapist_source` reaches the whole chain, see its docstring); or
        this row is an amendment created after the destruction, whose stamp came from
        `inherited_retention`. Either way `therapist_text_present` is now False, and stamping
        `never_existed` would erase a true destruction record and leave one version of a note
        naming the same material's fate differently from another — a stored record claiming a
        history that did not happen, the thing this whole module exists to prevent. So ANY prior
        destruction outcome is preserved verbatim, `purged_at_sign` included.
      - an amendment of a recorded note: `transcript_derived` is True (the Tier-1 cloud pin
        must keep holding) but the recording binds to the PARENT activity, so this row never
        held a transcript of its own.
      - a recording that was APPROVED and then discarded before sign: `transcript_derived`
        stays True forever (approve is one-way), so `purge_transcript_source`'s guard does
        NOT skip it — the purge does real, correct destructive work on the residue and stamps
        `purged_at_sign` over `discard_recording`'s earlier `discarded_at_review`. That stamp
        describes a real, earlier event; a purge that runs *after* it must not overwrite it
        with a *different* true statement that is nonetheless the wrong one to show.

    `prior_transcript_stamp` / `prior_therapist_stamp` — each read on `activity` before either
    purge ran — are what make the third/fourth and second cases resolvable: by the time this
    function runs, a purge may already have overwritten the stamp on `activity` in the database,
    so reading it here again would see only the purge's own claim, never the discard/delete it
    clobbered. Whenever this activity ends with no recording of its own and its prior stamp was
    `discarded_at_review`, or ends with no typed capture and its prior stamp named ANY
    destruction, that exact stamp — outcome AND original timestamp — is restored, verbatim: the
    sign that is happening now didn't cause that destruction, so it must not appear to.
    """
    prior_therapist_outcome = (prior_therapist_stamp or {}).get("outcome")
    if not therapist_text_present:
        if prior_therapist_outcome in DESTRUCTION_OUTCOMES:
            prior_at = (prior_therapist_stamp or {}).get("at")
            stamp_retention(
                activity, "therapist_source", prior_therapist_outcome,
                at=datetime.fromisoformat(prior_at) if prior_at else None,
            )
        else:
            stamp_retention(activity, "therapist_source", "never_existed")
    elif decision.therapist_source:
        stamp_retention(activity, "therapist_source", "kept")
    # else: purge_therapist_source already stamped `purged_at_sign` — a real destruction.

    if not had_own_recording:
        if prior_transcript_stamp and prior_transcript_stamp.get("outcome") == "discarded_at_review":
            prior_at = prior_transcript_stamp.get("at")
            stamp_retention(
                activity, "transcript", "discarded_at_review",
                at=datetime.fromisoformat(prior_at) if prior_at else None,
            )
        else:
            stamp_retention(activity, "transcript", "never_existed")
    elif decision.transcript:
        stamp_retention(activity, "transcript", "kept")
    # else: purge_transcript_source already stamped `purged_at_sign`.
