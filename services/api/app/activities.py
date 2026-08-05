# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Activities API: create, generate (streamed + persisted + audited), autosave, sign, amend."""

import json
import logging
import uuid
from collections.abc import AsyncIterator

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.config import settings
from app.db import SessionLocal, get_session
from app.generation import pipeline
from app.generation.attribution import detect_attributions
from app.generation.context import build_client_context, provenance_map
from app.generation.prompts import PROMPT_VERSION
from app.generation.safety import detect_lexicon, detect_safety, span_in_note
from app.generation.targets import build_target, is_cloud_model
from app.generation.verification import (
    SourceDoc,
    VerificationResult,
    build_client_record,
    verify_deterministic,
    verify_spans,
)
from app.models import (
    Activity,
    AuditEvent,
    Client,
    QuotationVerification,
    SafetyDetection,
    SessionRecording,
    TranscriptSegment,
    User,
)
from app.retention import (
    SOURCE_KINDS,
    amend_checkable,
    chain_activity_ids,
    decision_for,
    has_therapist_text,
    inherited_retention,
    purge_therapist_source,
    purge_transcript_source,
    record_sign_outcomes,
    retention_stamp,
    source_view,
)
from app.safety_view import assemble_safety
from app.schemas import (
    ActivityCreate,
    ActivityOut,
    ActivityRetentionUpdate,
    ActivityUpdate,
    ModelAuditView,
    SourceView,
)
from app.scoping import owned_activity_or_404, owned_client_or_404
from app.verification_view import assemble_verification

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/activities", tags=["activities"])


def _build_verification_sources(
    db: Session,
    client_id: uuid.UUID,
    client_dict: dict,
    user_input: str,
    exclude_activity_id: uuid.UUID,
) -> list[SourceDoc]:
    """Session-first verification corpus for one client (FR-VQ-3, per-client isolation).

    `exclude_activity_id` MUST be the id of the activity whose own content is being
    verified — including it in its own corpus lets a fabricated attribution "verify"
    against the very text it was copied from (a false-green). `generate` excludes the
    still-draft activity being generated; `amend` excludes the note being amended (the
    source of the copied content), NOT the new draft, which never matches the
    signed/amended status filter anyway. Shared by both call sites so they cannot
    diverge again.
    """
    prior = db.scalars(
        select(Activity)
        .where(Activity.client_id == client_id)
        .where(Activity.status.in_(("signed", "amended")))
        .where(Activity.id != exclude_activity_id)
        .order_by(Activity.created_at.desc())
    ).all()
    prior_dicts = [
        {"final_content": p.final_content, "date": p.created_at.date().isoformat()}
        for p in prior
    ]
    return [SourceDoc("This session", user_input), *build_client_record(client_dict, prior_dicts)]


def _should_persist_audit(status: str, had_recording: bool, recording_still_exists: bool) -> str:
    """I-2: the post-stream persist decision for `model_audit`, extracted so the race is
    unit-testable. The audit trail may contain the session transcript verbatim (copied into
    the generation prompt), so a purge that happened DURING streaming must win over the
    persist that runs after:
    - "skip":  the activity is no longer a draft — sign/delete already purged; never
               resurrect anything onto that row.
    - "none":  still a draft, but the recording that fed this generation was discarded
               mid-stream — the discard's model_audit=None is authoritative; write None,
               not the accumulator.
    - "write": still a draft with its source intact — persist the accumulator as before.
    """
    if status != "draft":
        return "skip"
    if had_recording and not recording_still_exists:
        return "none"
    return "write"


def _approved_transcript_block(db: Session, activity_id: uuid.UUID) -> str:
    """The reviewed transcript held for ONE activity, as the labelled block the note pipeline
    uses — or "" when there is none to read.

    APPROVED only, deliberately: an unreviewed transcript is raw ASR the clinician has not stood
    behind, and neither generation nor a safety scan may treat it as session material.

    Single home for the block's shape. `generate` builds the note's source text from it and
    `amend` scans it, and the two drifting apart is exactly the defect that produced the
    over-claim this helper was extracted to fix.
    """
    rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity_id))
    if rec is None or rec.status != "approved":
        return ""
    seg_texts = [
        s.text
        for s in db.scalars(
            select(TranscriptSegment)
            .where(TranscriptSegment.recording_id == rec.id)
            .order_by(TranscriptSegment.seq)
        )
        if s.text
    ]
    if not seg_texts:
        return ""
    return "--- Session transcript (reviewed by clinician) ---\n" + "\n".join(seg_texts)


def _join_source_text(user_input: str, transcript_block: str) -> str:
    """The one seam: the typed capture and the reviewed transcript as a single body of session
    material. Either half may be empty; both being empty yields ""."""
    if not transcript_block:
        return user_input
    return f"{user_input}\n\n{transcript_block}" if user_input else transcript_block


def _chain_transcript_block(db: Session, activity: Activity) -> str:
    """The reviewed transcript still held for `activity`'s NOTE, searched across its amendment
    chain — or "" when none survives.

    Chain-scoped, unlike `generate`'s own activity-scoped lookup, and the asymmetry is real
    rather than an oversight. A `SessionRecording` binds ONCE, to the activity that existed when
    recording started, so an amendment never has one of its own even though `transcript_derived`
    is copied onto it (C-2). An activity-scoped lookup therefore finds nothing the moment the
    note is amended twice — and "nothing found" is precisely the answer that produces the false
    "the deterministic pass ran" claim this is here to prevent. `generate` keeps the narrow
    lookup because widening it would change what is SENT to the model and verified against,
    which is a separate decision with its own design; reading more in order to scan more can
    only make a safety claim truer.

    Guarded on `transcript_derived` so a typed-only amend never pays for a chain walk.
    """
    if not activity.transcript_derived:
        return ""
    for aid in chain_activity_ids(db, activity):
        block = _approved_transcript_block(db, aid)
        if block:
            return block
    return ""


def _record_failed_attempt(aid: uuid.UUID, actor: str, headers_out: dict[str, str]) -> None:
    """A generation that died AFTER the de-identified note had already left for the cloud.

    Without this the run returns having written nothing, so the note carries no `provider`/
    `egress` at all and the trust receipt resolves to the positive claim "No model ran on this
    version." — understating egress, which is the one direction this product must never err in.

    Written ONLY when the gateway's own headers say egress happened. That is a positive signal,
    never an inference from a missing one: the gateway is the sole egress point, it emits these
    headers before it ever calls an outside adapter, and both Pass-1 analyses report into the
    same dict (see `_analyses`). So no headers, or headers saying `egress=false`, genuinely
    means nothing left — a refusal (409) and an unreachable gateway both land there, and for
    those "No model ran on this version." is true and stays.

    Recorded under its own `last_attempt` key rather than over the generation keys, because
    `ai_draft` still holds whatever the LAST SUCCESSFUL run produced. Overwriting `provider`/
    `egress` would re-attribute that visible text to a run that produced none of it; the
    receipt reads both and says each true thing about its own subject.

    Carries no note text — provider/tier/counts only, the same non-PHI shape as the AuditEvent
    below, so this is safe on a row whose content may be purged at any moment.
    """
    egress = headers_out.get("X-TN-Egress", "false").strip().lower() == "true"
    with SessionLocal() as s:
        a = s.get(Activity, aid)
        if a is not None and a.status == "draft" and egress:
            a.provenance = {
                **(a.provenance or {}),
                "last_attempt": {
                    "outcome": "no_response",
                    "egress": True,
                    "provider": headers_out.get("X-TN-Provider", "local"),
                    "tier": int(headers_out.get("X-TN-Tier", "1")),
                    "entities_redacted": int(headers_out.get("X-TN-Entities-Redacted", "0")),
                },
            }
            s.add(a)
        # Telemetry for the attempt regardless of the row's state — the success path records an
        # inference event too, and an egress that failed is exactly as worth counting as one
        # that worked. No content, so the non-draft case is safe.
        s.add(AuditEvent(
            action="inference_failed", target=str(aid), actor=actor,
            tier=int(headers_out.get("X-TN-Tier", "1")),
            provider=headers_out.get("X-TN-Provider", "local"),
            egress=egress,
            anonymization_status=headers_out.get("X-TN-Anonymization", "not_applicable_local"),
        ))
        s.commit()


@router.post("", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
def create(
    body: ActivityCreate, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Activity:
    owned_client_or_404(db, user, body.client_id)
    obj = Activity(
        client_id=body.client_id,
        type=body.type,
        status="draft",
        inputs=body.inputs,
        format=body.format,
        minimum_inference_tier=1,
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("", response_model=list[ActivityOut])
def list_for_client(
    client_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> list[Activity]:
    owned_client_or_404(db, user, client_id)
    return list(db.scalars(select(Activity).where(Activity.client_id == client_id)))


@router.get("/{activity_id}", response_model=ActivityOut)
def get_one(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Activity:
    obj = owned_activity_or_404(db, user, activity_id)
    rows = db.scalars(
        select(QuotationVerification).where(QuotationVerification.activity_id == activity_id)
    ).all()
    obj.verification = assemble_verification(rows)  # ad-hoc attr; ActivityOut reads it via from_attributes
    safety_rows = db.scalars(
        select(SafetyDetection).where(SafetyDetection.activity_id == activity_id)
    ).all()
    safety_prov = (obj.provenance or {}).get("safety") or {}
    scan_status = safety_prov.get("scan_status", "complete")
    review_acknowledged = bool(safety_prov.get("review_acknowledged", False))
    obj.safety = assemble_safety(safety_rows, scan_status, review_acknowledged)
    obj.amend_checkable = amend_checkable(obj)
    return obj


@router.post("/{activity_id}/generate")
def generate(
    activity_id: uuid.UUID, model: str | None = None,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> StreamingResponse:
    activity = owned_activity_or_404(db, user, activity_id)
    if activity.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "cannot regenerate a signed note")
    client = db.get(Client, activity.client_id)
    if client is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "client not found")
    client_dict = {c.name: getattr(client, c.name) for c in Client.__table__.columns}
    ctx = build_client_context(client_dict)
    user_input = (activity.inputs or {}).get("text", "")
    # M2b-1 (spec §7, NFR-SEC-1): a recorded-session note is hard-pinned Tier-1 — no firewall
    # exception, cannot be raised. Refused server-side, not merely hidden in the picker.
    rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity_id))
    # The APPROVED transcript joins the typed capture as generation source (spec §5): one
    # seam — user_input feeds the prompt, the safety scan, and the verification sources alike.
    # Activity-scoped (not chain-scoped): what this note is GENERATED from must stay exactly
    # what it has always been. `amend`'s scan reads wider — see `_chain_transcript_block`.
    user_input = _join_source_text(user_input, _approved_transcript_block(db, activity_id))
    # Nothing to draft from means nothing to draft: asking the model for a clinical note over an
    # empty source is asking it to invent one, which is the single thing this product exists not
    # to do. Placed AFTER the transcript join so a recorded session with no typed capture — the
    # normal recorded case — still generates. Server-side rather than UI-side on purpose: the
    # same posture as the cloud pin, where hiding the option in the picker is never the
    # enforcement point.
    if not user_input.strip():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "nothing to draft from — this note has no source material",
        )
    fmt = activity.format
    aid = activity.id
    actor = user.username
    user_scope = str(user.id)  # captured before the async generator (like aid/actor)
    had_recording = rec is not None  # captured at generate-start for the persist guard (I-2)
    chosen_model = model or settings.default_model
    # Pin check runs on the RESOLVED model, not the request param: if the request omits
    # ?model= and the server default were ever (mis)configured to a cloud model, checking
    # only `model` would silently let a recorded-session transcript egress to the cloud.
    # rec-exists OR transcript_derived: the flag keeps the pin holding on an amended
    # recorded note, where the recording row itself was purged at sign (C-2).
    if (rec is not None or activity.transcript_derived) and is_cloud_model(chosen_model):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "this note is built from a session recording — it stays on equipment you "
            "control, so cloud models are unavailable",
        )
    target = build_target(chosen_model, activity.type, client_dict)

    async def gen() -> AsyncIterator[bytes]:
        pieces: list[str] = []
        succeeded = True
        headers_out: dict[str, str] = {}
        model_audit_acc: list = []
        try:
            async for piece in pipeline.stream_two_pass(
                user_input, ctx, fmt, headers_out=headers_out, target=target, user_scope=user_scope,
                audit=model_audit_acc,
            ):
                pieces.append(piece)
                yield (json.dumps({"type": "chunk", "text": piece}) + "\n").encode()
        except httpx.HTTPStatusError as exc:
            succeeded = False
            if exc.response.status_code == 409:
                reason = exc.response.headers.get("X-TN-Refusal-Reason", "unavailable")
                logger.error("gateway refused egress reason=%s base_url=%s", reason, settings.gateway_base_url)
                if reason == "provider_unavailable":
                    message = (
                        # No location claim: the key lives in the gateway's store on whatever
                        # equipment hosts the stack, which on a LAN deployment is not the machine
                        # she is reading this on. Naming no place is both shorter and true.
                        "cloud generation unavailable — the selected cloud provider isn't "
                        "configured (no API key). Pick a local model or set the key."
                    )
                elif reason == "residual_after_scrub":
                    message = (
                        "generation blocked — the privacy firewall couldn't fully de-identify "
                        "this note, so nothing was sent. Your data stayed on equipment you control."
                    )
                elif reason == "tier_floor":
                    message = (
                        "cloud generation unavailable — this note's privacy setting doesn't "
                        "allow the selected cloud tier."
                    )
                elif reason == "ineligible_type":
                    message = "this activity type must stay on equipment you control and can't use a cloud model."
                else:
                    message = f"cloud generation unavailable — egress was refused ({reason})."
            else:
                logger.error("gateway returned error status=%s base_url=%s",
                             exc.response.status_code, settings.gateway_base_url)
                message = "local generation unavailable — the local model service could not be reached"
            yield (json.dumps({"type": "error", "message": message}) + "\n").encode()
        except httpx.RequestError as exc:
            succeeded = False
            logger.error(
                "gateway request failed type=%s base_url=%s",
                type(exc).__name__, settings.gateway_base_url,
            )
            yield (json.dumps({
                "type": "error",
                "message": "local generation unavailable — the local model service could not be reached",
            }) + "\n").encode()

        if not succeeded:
            _record_failed_attempt(aid, actor, headers_out)
            return

        note = "".join(pieces)
        spans = detect_attributions(note)
        # Persist and audit AFTER streaming, with a fresh session (the request-scoped
        # session would already be closed by the time Starlette drives this generator).
        # Never log the prompt/note text — PHI hygiene.
        with SessionLocal() as s:
            a = s.get(Activity, aid)
            if a is None or a.status != "draft":
                # I-2: a sign or delete won the race during streaming — that purge is
                # authoritative. Never write draft content (ai_draft/provenance/model_audit/
                # verification/safety rows) back onto a signed/amended/deleted row: it would
                # resurrect transcript-bearing state after its purge and add safety rows that
                # bypass sign's acknowledgment gate. Only the non-PHI inference AuditEvent
                # (action/tier/provider/egress — telemetry, no content) is still recorded.
                s.add(AuditEvent(
                    action="inference", target=str(aid), actor=actor,
                    tier=int(headers_out.get("X-TN-Tier", "1")),
                    provider=headers_out.get("X-TN-Provider", "local"),
                    egress=headers_out.get("X-TN-Egress", "false").strip().lower() == "true",
                    anonymization_status=headers_out.get("X-TN-Anonymization", "not_applicable_local"),
                ))
                s.commit()
                return
            a.ai_draft = note
            egress = headers_out.get("X-TN-Egress", "false").strip().lower() == "true"
            # Spread the existing provenance rather than replacing it. `amend` writes
            # `amends_id` here, and `chain_activity_ids` walks that link to build the
            # amendment chain — a wholesale overwrite orphans a regenerated amendment from
            # its own chain, so the chain-scoped therapist-source purge silently misses its
            # copy of the capture and a "this deletes it from all N versions" promise
            # becomes false. The retention stamp and the safety block live here too. The
            # generation keys below still overwrite their own previous values, which is
            # correct — they describe the run that just finished.
            a.provenance = {
                **(a.provenance or {}),
                "model": chosen_model,   # the ACTUAL model used, not the static default label
                "prompt_version": PROMPT_VERSION,
                "paradigm": "free_form",
                "provenance_map": provenance_map(note, user_input, fmt),
                "tier": int(headers_out.get("X-TN-Tier", "1")),
                "provider": headers_out.get("X-TN-Provider", "local"),
                "egress": egress,
                "entities_redacted": int(headers_out.get("X-TN-Entities-Redacted", "0")),
            }
            # `model_audit_acc` is assigned here but still appended to below by verify_spans
            # (verification-judge) and detect_safety (safety-scan) before commit. That's
            # intentional, not a bug: this is the same list object, so `a.model_audit` reads
            # the live list at flush/commit time — the later appends land in the same
            # persisted value without needing a second assignment.
            # I-2 guard: if the recording that fed this generation was DISCARDED during
            # streaming, the discard's model_audit=None purge is authoritative — write None
            # (the audit may contain the transcript verbatim), never the accumulator.
            rec_still_exists = s.scalar(
                select(SessionRecording.id).where(SessionRecording.activity_id == aid)
            ) is not None
            if _should_persist_audit(a.status, had_recording, rec_still_exists) == "write":
                a.model_audit = model_audit_acc
            else:
                a.model_audit = None
            s.add(a)

            sources = _build_verification_sources(s, a.client_id, client_dict, user_input, exclude_activity_id=aid)
            results = await verify_spans(
                spans, sources, judge_enabled=settings.verification_judge_enabled,
                target=target, user_scope=user_scope, audit=model_audit_acc,
            )
            for vr in results:
                s.add(QuotationVerification(
                    activity_id=aid, claim_text=vr.claim_text, source_ref=vr.source_ref,
                    stage=vr.stage, result=vr.result, confidence=vr.confidence,
                ))

            safety_spans, scan_status = await detect_safety(
                user_input, model_enabled=settings.safety_model_enabled, user_scope=user_scope,
                audit=model_audit_acc,
            )
            for sp in safety_spans:
                s.add(SafetyDetection(
                    activity_id=aid, category=sp.category, span_text=sp.text,
                    detected_by=sp.detected_by, in_note=span_in_note(sp.text, note),
                ))
            a.provenance = {**a.provenance, "safety": {"scan_status": scan_status}}

            egress = headers_out.get("X-TN-Egress", "false").strip().lower() == "true"
            s.add(AuditEvent(
                action="inference", target=str(aid), actor=actor,
                tier=int(headers_out.get("X-TN-Tier", "1")),
                provider=headers_out.get("X-TN-Provider", "local"),
                egress=egress,
                anonymization_status=headers_out.get("X-TN-Anonymization", "not_applicable_local"),
            ))
            s.commit()

    return StreamingResponse(gen(), media_type="application/x-ndjson")


@router.put("/{activity_id}", response_model=ActivityOut)
def update(
    activity_id: uuid.UUID, body: ActivityUpdate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> Activity:
    a = owned_activity_or_404(db, user, activity_id)
    if a.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "signed notes are immutable")
    if body.final_content is not None:
        a.final_content = body.final_content
    if body.inputs is not None:
        # M2b-1 (spec §7): generate persists the typed capture onto the SAME activity that
        # ambient recording bound at record-start — never a second activity. `a.status` is
        # already guaranteed "draft" by the check above, so no separate 409 is needed here;
        # the draft-only guard is shared with final_content.
        #
        # 2026-08-01: but `inputs` is replaced WHOLESALE, so a body that blanks `text` — or
        # simply omits it — destroyed the therapist's capture and wrote no `retention` stamp at
        # all. A destruction with no record, in the feature whose premise is that every
        # destruction leaves one; every other path (sign, per-note delete, bulk delete, discard)
        # stamps. Refusing rather than stamping, for two reasons:
        #
        #   - a stamp alone would be a FALSE receipt. `model_audit` embeds the capture verbatim
        #     in the stored generation prompt and `ai_draft` is derived from it, so claiming
        #     "deleted" while the same text sits in two other columns is worse than claiming
        #     nothing.
        #   - `purge_therapist_source` would over-destroy. On a draft (no `final_content`) it
        #     purges ALL of the activity's mindmap groundings — work she never asked to lose,
        #     triggered by clearing a text box.
        #
        # The product already answered this: `delete_source` refuses on a draft with "a draft's
        # source is still in use — delete the draft instead". There is deliberately no "destroy
        # my capture but keep the draft" operation, and this endpoint was quietly providing one.
        # Replacing a capture with a DIFFERENT capture is an ordinary edit and stays allowed —
        # the material is still there.
        if has_therapist_text(a) and not (body.inputs.get("text") or "").strip():
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                # Reaches a therapist verbatim: CaptureForm surfaces an ApiError's `detail` as
                # the generate error. "My own notes" is SourcePanel's own label for this
                # material, so the sentence names the same thing she sees named there.
                "your own notes stay with this draft until you sign — clearing them here would "
                "destroy them with no record. Delete the draft if you want them gone, or choose "
                "what to keep when you sign",
            )
        a.inputs = body.inputs
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


@router.post("/{activity_id}/safety/{detection_id}/acknowledge", status_code=status.HTTP_200_OK)
def acknowledge_safety(activity_id: uuid.UUID, detection_id: uuid.UUID,
                       user: User = Depends(current_user),
                       db: Session = Depends(get_session)) -> dict:
    owned_activity_or_404(db, user, activity_id)
    det = db.get(SafetyDetection, detection_id)
    if det is None or det.activity_id != activity_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "safety detection not found")
    det.acknowledged = True
    det.acknowledged_at = func.now()
    det.acknowledged_by = "local-user"
    db.add(det)
    db.commit()
    return {"acknowledged": True}


@router.post("/{activity_id}/safety/acknowledge-review", status_code=status.HTTP_200_OK)
def acknowledge_safety_review(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    a = owned_activity_or_404(db, user, activity_id)
    prov = dict(a.provenance or {})
    prov["safety"] = {**prov.get("safety", {}), "review_acknowledged": True}
    a.provenance = prov
    db.add(a)
    db.commit()
    return {"review_acknowledged": True}


@router.post("/{activity_id}/sign", response_model=ActivityOut)
def sign(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Activity:
    a = owned_activity_or_404(db, user, activity_id)
    if a.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "already signed")
    unack = db.scalars(
        select(SafetyDetection)
        .where(SafetyDetection.activity_id == activity_id)
        .where(SafetyDetection.acknowledged.is_(False))
    ).first()
    if unack is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "unacknowledged safety content")
    safety_prov = (a.provenance or {}).get("safety") or {}
    if safety_prov.get("scan_status") == "model_unavailable" and not safety_prov.get("review_acknowledged"):
        raise HTTPException(status.HTTP_409_CONFLICT, "safety scan incomplete — review acknowledgment required")
    # Session-source retention (slice 1): what survives sign is the therapist's choice,
    # resolved activity -> client -> workspace. Defaults reproduce pre-feature behavior.
    # The rule itself, and both purges below, live ONLY in app/retention.py — sign() just
    # resolves the decision and calls into them.
    decision = decision_for(db, a)
    # M2b-1 (spec §4): an UNAPPROVED recording blocks signing — the therapist must decide
    # (approve or discard) so client audio is never purged, or kept, silently.
    rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity_id))
    if rec is not None:
        if rec.status != "approved":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "recording pending review — approve or discard it before signing",
            )
        if not decision.transcript:
            db.delete(rec)  # cascade removes the transcript segments; chunks are already gone
    # Captured BEFORE the purges: a purge stamps the event it performed and cannot tell a real
    # destruction from a vacuous one — and, for an APPROVED-then-discarded recording, the purge
    # runs for real (transcript_derived stays True forever) and would overwrite discard's own
    # stamp. Likewise `prior_therapist_stamp`: this row may already be `deleted_on_demand` from
    # an earlier on-demand delete on a signed chain sibling (purge_therapist_source is
    # chain-wide and can reach an open draft amendment), and signing it now must not erase that
    # true record into `never_existed` just because the purge already emptied its text (Finding
    # 2, 2026-07-28 review). record_sign_outcomes uses both to correct what the purges get wrong.
    therapist_text_present = has_therapist_text(a)
    had_own_recording = rec is not None
    prior_transcript_stamp = retention_stamp(a, "transcript")
    prior_therapist_stamp = retention_stamp(a, "therapist_source")
    if a.final_content is None:
        a.final_content = a.ai_draft
    # Two symmetric purges, each fired only when its own decision boolean says "don't keep it".
    # Transcript purge is scoped to THIS activity; therapist-source purge is scoped to the whole
    # amendment chain (trap A — amend duplicates the capture onto every row). See
    # purge_transcript_source's docstring for why the two scopes must differ. chain_activity_ids
    # is computed lazily, only when actually needed, so a typed-only sign under default
    # preferences never pays for a client-wide activity scan.
    if not decision.transcript:
        purge_transcript_source(db, a, outcome="purged_at_sign")
    if not decision.therapist_source:
        purge_therapist_source(db, chain_activity_ids(db, a), outcome="purged_at_sign")
    record_sign_outcomes(
        a, decision,
        therapist_text_present=therapist_text_present,
        had_own_recording=had_own_recording,
        prior_transcript_stamp=prior_transcript_stamp,
        prior_therapist_stamp=prior_therapist_stamp,
    )
    a.status = "signed"
    a.model_audit = None
    db.add(a)
    db.add(AuditEvent(action="sign", target=str(activity_id), actor=user.username))
    db.commit()
    db.refresh(a)
    return a


@router.post("/{activity_id}/amend", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
def amend(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> Activity:
    src = owned_activity_or_404(db, user, activity_id)
    if src.status != "signed":
        raise HTTPException(status.HTTP_409_CONFLICT, "only signed notes can be amended")
    client = db.get(Client, src.client_id)
    client_dict = {c.name: getattr(client, c.name) for c in Client.__table__.columns}
    content = src.final_content or src.ai_draft or ""
    user_input = (src.inputs or {}).get("text", "")

    new = Activity(
        client_id=src.client_id, type=src.type, status="draft", format=src.format,
        inputs=src.inputs, ai_draft=src.ai_draft, final_content=src.final_content,
        # C-2: an amended recorded note remains transcript-derived — the cloud pin
        # (NFR-SEC-1) must keep holding on the amendment draft.
        transcript_derived=src.transcript_derived,
        minimum_inference_tier=1,
        provenance={
            "amends_id": str(src.id),
            "provenance_map": provenance_map(content, user_input, src.format or "PIRP"),
            # A destroyed therapist source is inherited, because `inputs` is (trap A) — without
            # this, an amendment created after a deletion signs as `never_existed` and erases a
            # destruction she performed. The rule and its bounds live in retention.py.
            **inherited_retention(src),
        },
    )
    src.status = "amended"
    db.add_all([new, src])
    db.flush()  # assign new.id before writing its verification rows

    # Re-verify the amended draft against the current record (deterministic only on amend:
    # the judge is optional and this endpoint is synchronous — honest degradation applies).
    # Exclude `src.id` (the note being amended), NOT `new.id`: `content` was copied FROM
    # src, so leaving src in its own corpus would let a fabricated attribution exact-match
    # the very text it was copied from (a false-green laundered through amend — the P0-1
    # bug this helper exists to prevent). `new` is still a "draft" and never matches the
    # signed/amended status filter, so excluding it was always a no-op.
    sources = _build_verification_sources(db, src.client_id, client_dict, user_input, exclude_activity_id=src.id)
    for span in detect_attributions(content):
        vr = verify_deterministic(span, sources)
        if vr is None:
            vr = VerificationResult(span.target_text, None, "tolerant", "unverified", None)
        db.add(QuotationVerification(
            activity_id=new.id, claim_text=vr.claim_text, source_ref=vr.source_ref,
            stage=vr.stage, result=vr.result, confidence=vr.confidence,
        ))

    # Lexicon-only, not "complete": amend is a synchronous endpoint and never runs the safety
    # model pass on the amended draft — only the deterministic lexicon floor below. Labeling
    # this "complete" would be dishonest about what actually ran (ADR-0005).
    #
    # 2026-08-01: the scan now reads the RETAINED TRANSCRIPT as well as the typed capture.
    # Before this it read `inputs["text"]` alone, so on a recorded note whose transcript the
    # therapist chose to KEEP — the half holding the client's own words, and therefore the half
    # most likely to carry a safety-relevant statement — nothing was scanned, while the stamp
    # still said `lexicon_only`: a deterministic pass claimed over material never read. The gap
    # was unreachable until retention slice 1 made keeping a transcript possible (sign purged it
    # unconditionally before), which is why it survived this long.
    #
    # Retention slice 1 (spec §7): `scan_text` can still be empty for more than one reason — she
    # chose not to keep her typed source, chose not to keep the transcript, or never had either.
    # `scan_status` must not guess which — it can only truthfully say the lexicon floor did not
    # run. "not_run" claims exactly that and nothing more. Amend itself is NEVER blocked (D6):
    # amending is how a clinician corrects their own record.
    #
    # The VERIFICATION corpus above is deliberately NOT widened to match: `amend_checkable`
    # (retention.py) reports a transcript-derived note as un-checkable, and making that claim
    # true is a separate design with a separate promise attached. Reading more in order to SCAN
    # more can only make a safety claim truer; reading more in order to VERIFY more changes what
    # the product tells her it checked against.
    scan_text = _join_source_text(user_input, _chain_transcript_block(db, src))
    if scan_text.strip():
        for sp in detect_lexicon(scan_text):
            db.add(SafetyDetection(
                activity_id=new.id, category=sp.category, span_text=sp.text,
                detected_by=sp.detected_by, in_note=span_in_note(sp.text, content),
            ))
        scan_status = "lexicon_only"
    else:
        scan_status = "not_run"
    # Stamped, never derived (spec 2026-07-31 §5): this records whether the check was available
    # AT THIS MOMENT. Recomputing it on read would let a later source deletion rewrite the
    # history of a signed clinical record — a note amended while its capture was present would
    # begin claiming it never was. `src` is the note being amended: the corpus question is about
    # ITS material, which `new` inherits.
    new.provenance = {
        **new.provenance,
        "safety": {"scan_status": scan_status},
        "amend": {"checked_against_original": amend_checkable(src)},
    }

    db.add(AuditEvent(action="amend", target=str(src.id), actor=user.username))
    db.commit()
    db.refresh(new)
    return new


@router.get("/{activity_id}/audit", response_model=ModelAuditView)
def get_audit(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    a = owned_activity_or_404(db, user, activity_id)
    if a.status != "draft":
        # Signed (or amended-away): sign() unconditionally nulls model_audit, so the note's own
        # provenance already says the audit was cleared at that moment — "cleared" names a real
        # event that really happened to THIS note.
        return {"status": "cleared", "calls": []}
    if a.model_audit:
        return {"status": "available", "calls": a.model_audit}
    # Still a draft — never signed — yet nothing is stored: either generation never ran, or the
    # 2026-08-01 draft-scoped source delete nulled it along with the capture it was built from
    # (purge_therapist_source). The server cannot tell those apart here, and "cleared when this
    # note was signed" would name an event (a sign) that has never happened on this note.
    return {"status": "unavailable", "calls": []}


@router.get("/{activity_id}/source", response_model=SourceView)
def get_source(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> dict:
    """What session source material this note still holds, and why anything is absent.

    Strictly read-only — opening the panel never writes. The assembly lives in retention.py so
    the panel cannot display a state the server would not act on.
    """
    a = owned_activity_or_404(db, user, activity_id)
    return source_view(db, a)


@router.put("/{activity_id}/retention", response_model=ActivityOut)
def set_activity_retention(
    activity_id: uuid.UUID, body: ActivityRetentionUpdate,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> Activity:
    """Per-session override — the narrowest level of the activity -> client -> workspace chain.

    `exclude_unset` keeps an explicit `null` (inherit) distinct from an omitted field (leave
    alone); conflating them would silently reset the other source's override.
    """
    a = owned_activity_or_404(db, user, activity_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(a, field, value)
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


@router.delete("/{activity_id}/source/{kind}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source(
    activity_id: uuid.UUID, kind: str,
    user: User = Depends(current_user), db: Session = Depends(get_session),
) -> None:
    """Destroy one source kind, on demand.

    Calls the SAME purge functions sign() calls. A separate implementation here would make
    "delete" mean a smaller thing than it does at sign: the in_note=False detections, under_call
    feedback and non-surviving mindmap quotes would quietly outlive a deletion she was told was
    complete. `ai_draft` is the one deliberate exception (2026-08-01): on a row still being
    drafted (no `final_content` yet) it IS the note she is writing, not residue, so the
    `therapist_source` branch below passes `keep_draft_notes=True` to keep it — see
    `purge_therapist_source`'s docstring.

    Scopes otherwise match sign() exactly, and deliberately differ from each other: therapist
    material is duplicated onto every chain row by amend (trap A), so its purge is chain-wide; a
    recording binds to the version that made it, so chain-scoping the transcript purge would
    destroy a recording she chose to keep at an earlier sign.
    """
    if kind not in SOURCE_KINDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "unknown source kind")
    a = owned_activity_or_404(db, user, activity_id)
    if kind == "therapist_source":
        ids = chain_activity_ids(db, a)
        if not any(
            has_therapist_text(row)
            for row in db.scalars(select(Activity).where(Activity.id.in_(ids)))
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "nothing to delete")
        # 2026-08-01: allowed on a DRAFT as well as a signed note. Previously every draft was
        # refused here ("a draft's source is still in use"), which left her only able to destroy
        # the whole draft — and an accidental back door (`PUT` replacing `inputs` wholesale) doing
        # it with no record at all. `keep_draft_notes` is what makes this safe: the source is
        # destroyed, the note she is drafting is not.
        purge_therapist_source(db, ids, outcome="deleted_on_demand", keep_draft_notes=True)
    else:
        # The transcript keeps the draft refusal (scope decision, 2026-08-01): it has its own
        # pre-approval escape hatch in `discard_recording`, and destroying an approved transcript
        # mid-draft is a separate question — it is what a recorded note was drafted FROM.
        # `== "draft"`, not `!= "signed"`: deliberately also permits deleting FROM an "amended" row
        # (the recording-holding parent of an amendment chain becomes "amended", not "signed", the
        # moment its child is created — see amend()'s `src.status = "amended"` — and its own
        # transcript must stay deletable). A future tightening to `!= "signed"` would silently make
        # that recording undeletable, so this stays spelled out rather than inverted (Finding 6,
        # 2026-07-28 review).
        if a.status == "draft":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "a draft's source is still in use — delete the draft instead",
            )
        rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == a.id))
        if rec is None:
            # This version holds no recording of its own. Refusing keeps the asymmetry
            # honest: deleting "from here" must never reach the version that actually holds it.
            raise HTTPException(status.HTTP_409_CONFLICT, "this note holds no recording")
        # Fail loud on an invariant this route relies on rather than asserting it silently
        # (Finding 5, 2026-07-28 review): a recording can only exist here if it was approved,
        # and approve_recording sets transcript_derived=True unconditionally and never resets
        # it. If that ever drifted, purge_transcript_source's own guard would silently skip
        # stamping below while this route still destroys the recording and its segments for
        # real — a real deletion the panel would keep reporting as "kept".
        if not a.transcript_derived:
            raise RuntimeError(
                f"activity {a.id} holds a recording but is not transcript_derived — "
                "purge_transcript_source would not stamp this deletion"
            )
        db.delete(rec)  # cascade removes segments; chunks were purged at approval
        purge_transcript_source(db, a, outcome="deleted_on_demand")

    db.add(AuditEvent(action=f"delete_source:{kind}", target=str(activity_id), actor=user.username))
    db.commit()


@router.delete("/{activity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_activity(
    activity_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_session)
) -> None:
    a = owned_activity_or_404(db, user, activity_id)
    if a.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "only draft notes can be deleted")
    # QuotationVerification/SafetyDetection rows FK activity_id ON DELETE CASCADE; model_audit is on the row.
    db.delete(a)
    db.add(AuditEvent(action="delete_draft", target=str(activity_id), actor=user.username))
    db.commit()
