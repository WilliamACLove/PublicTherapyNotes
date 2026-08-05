# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""M2b-1 ambient-recording lifecycle (FR-CAP-6/7/8). The privacy spine, in code:
- creation is HARD-GATED on a logged consent record (app/consent.py) — server-side, every time;
- chunks are Fernet-encrypted at rest from the first byte and audio flows ONLY to the local
  transcription service — never the gateway, never any cloud provider;
- nothing here is logged beyond counts/status (no audio bytes, no transcript text);
- purge endpoints (approve/discard, Task 5) make the retention promise real.
The recording is bound to its activity at creation, so a transcript can only land on the
activity where recording started (the M2a dictateToken cross-client class, solved structurally)."""
import logging
import re
import uuid

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.config import settings
from app.consent import active_consent
from app.db import get_session
from app.models import (
    Activity,
    AuditEvent,
    RecordingChunk,
    SessionRecording,
    TranscriptSegment,
    User,
)
from app.retention import stamp_retention
from app.schemas import RecordingCreate, RecordingOut, SegmentOut, SegmentPatch
from app.scoping import owned_activity_or_404, owned_client_or_404, owned_recording_or_404

logger = logging.getLogger(__name__)
router = APIRouter(tags=["recordings"])

CHUNK_MAX_BYTES = 5 * 1024 * 1024  # ~30s of opus is ~100KB; 5MB is a generous per-chunk ceiling
# Transcribing a whole session on CPU can take minutes — the read timeout must cover it.
_TRANSCRIBE_TIMEOUT = httpx.Timeout(connect=5.0, read=1800.0, write=120.0, pool=5.0)


def _out(rec: SessionRecording, db: Session) -> RecordingOut:
    n = len(
        db.scalars(
            select(TranscriptSegment.id).where(TranscriptSegment.recording_id == rec.id)
        ).all()
    )
    return RecordingOut(
        id=rec.id,
        activity_id=rec.activity_id,
        status=rec.status,
        mime_type=rec.mime_type,
        started_at=rec.started_at,
        finalized_at=rec.finalized_at,
        error_detail=rec.error_detail,
        segment_count=n,
    )


@router.post(
    "/v1/activities/{activity_id}/recording",
    response_model=RecordingOut,
    status_code=status.HTTP_201_CREATED,
)
def create_recording(
    activity_id: uuid.UUID,
    body: RecordingCreate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> RecordingOut:
    a = owned_activity_or_404(db, user, activity_id)
    if a.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, "recording requires a draft note")
    # FR-CAP-7: no recording without an affirmative consent record. Server-side, every time.
    if active_consent(db, a.client_id) is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "recording requires client consent on file"
        )
    if db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "a recording already exists for this note")
    rec = SessionRecording(activity_id=activity_id, mime_type=body.mime_type)
    db.add(rec)
    db.add(AuditEvent(action="recording_started", target=str(activity_id), actor=user.username))
    db.commit()
    db.refresh(rec)
    return _out(rec, db)


@router.post("/v1/recordings/{recording_id}/chunks", status_code=status.HTTP_204_NO_CONTENT)
async def append_chunk(
    recording_id: uuid.UUID,
    seq: int,
    audio: UploadFile = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> None:
    rec = owned_recording_or_404(db, user, recording_id)
    if rec.status != "recording":
        raise HTTPException(status.HTTP_409_CONFLICT, "recording is not accepting audio")
    data = await audio.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "empty chunk")
    if len(data) > CHUNK_MAX_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "chunk too large")
    existing = db.scalar(
        select(RecordingChunk).where(
            RecordingChunk.recording_id == recording_id, RecordingChunk.seq == seq
        )
    )
    if existing is not None:
        # A genuine network retry re-sends identical bytes: idempotent no-op. A different
        # payload at an already-stored seq is a client bug, not a retry -- never silently
        # drop it and never silently overwrite the stored audio; fail loud instead.
        # Byte-compare, not size-compare (m2): same-size different-bytes is still corruption.
        if existing.size_bytes == len(data) and existing.audio == data:
            return
        raise HTTPException(status.HTTP_409_CONFLICT, "chunk seq already stored with different audio")
    db.add(RecordingChunk(recording_id=recording_id, seq=seq, audio=data, size_bytes=len(data)))
    db.commit()
    logger.info("chunk stored seq=%d bytes=%d", seq, len(data))  # counts only, never audio


@router.get("/v1/activities/{activity_id}/recording", response_model=RecordingOut)
def get_activity_recording(
    activity_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> RecordingOut:
    owned_activity_or_404(db, user, activity_id)
    rec = db.scalar(select(SessionRecording).where(SessionRecording.activity_id == activity_id))
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no recording for this note")
    return _out(rec, db)


@router.get("/v1/clients/{client_id}/recording", response_model=RecordingOut)
def get_client_pending_recording(
    client_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> RecordingOut:
    """The newest recording on any of the client's DRAFT activities — the UI's recovery probe
    (an interrupted or pending recording is never invisible, spec §4)."""
    owned_client_or_404(db, user, client_id)
    rec = db.scalar(
        select(SessionRecording)
        .join(Activity, SessionRecording.activity_id == Activity.id)
        .where(Activity.client_id == client_id, Activity.status == "draft")
        .order_by(SessionRecording.started_at.desc())
    )
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no recording for this client")
    return _out(rec, db)


@router.post("/v1/recordings/{recording_id}/finalize", response_model=RecordingOut)
async def finalize_recording(
    recording_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> RecordingOut:
    """Assemble the chunks and transcribe LOCALLY. Callable from 'recording' (normal stop),
    'transcribing' (a retry after an interrupted finalize), and 'error' (retry) — it replaces
    any prior segments, so a retry can't double-transcribe."""
    rec = owned_recording_or_404(db, user, recording_id)
    if rec.status not in ("recording", "transcribing", "error"):
        raise HTTPException(status.HTTP_409_CONFLICT, "recording already transcribed")
    chunks = list(
        db.scalars(
            select(RecordingChunk)
            .where(RecordingChunk.recording_id == recording_id)
            .order_by(RecordingChunk.seq)
        )
    )
    if not chunks:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "no audio captured")
    rec.status = "transcribing"
    rec.error_detail = None
    db.add(rec)
    db.commit()
    audio_bytes = b"".join(c.audio for c in chunks)
    files = {"audio": ("session.audio", audio_bytes, rec.mime_type)}
    try:
        async with httpx.AsyncClient(timeout=_TRANSCRIBE_TIMEOUT) as http:
            resp = await http.post(
                f"{settings.transcription_base_url}/v1/transcribe",
                params={"segments": "true"},
                files=files,
            )
        resp.raise_for_status()
        segs = resp.json()["segments"]
    except httpx.HTTPStatusError as exc:
        rec.status = "error"
        rec.error_detail = "transcription_failed"
        db.add(rec)
        db.commit()
        logger.error("transcription service error status=%s", exc.response.status_code)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "transcription failed") from exc
    except httpx.RequestError as exc:
        rec.status = "error"
        rec.error_detail = "transcription_unavailable"
        db.add(rec)
        db.commit()
        logger.error("transcription service unreachable: %s", type(exc).__name__)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "transcription unavailable"
        ) from exc
    # replace any prior segments (retry path) — never duplicate
    for old in db.scalars(
        select(TranscriptSegment).where(TranscriptSegment.recording_id == recording_id)
    ):
        db.delete(old)
    for i, s in enumerate(segs):
        db.add(
            TranscriptSegment(
                recording_id=recording_id,
                seq=i,
                start_ms=s["start_ms"],
                end_ms=s["end_ms"],
                text=s["text"],
            )
        )
    rec.status = "ready_for_review"
    from sqlalchemy import func as sa_func

    rec.finalized_at = sa_func.now()
    db.add(rec)
    db.add(AuditEvent(action="recording_transcribed", target=str(rec.activity_id), actor=user.username))
    db.commit()
    db.refresh(rec)
    logger.info("finalize ok chunks=%d segments=%d", len(chunks), len(segs))  # counts only
    return _out(rec, db)


_RANGE_RE = re.compile(r"bytes=(\d+)-(\d*)$")


@router.get("/v1/recordings/{recording_id}/audio")
def get_audio(
    recording_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> Response:
    """Playback of the RETAINED audio for transcript review. After approval the chunks are
    purged and this honestly 404s — there is no audio to serve. Single-range requests get
    a real 206 (I-3: Safari's <audio> probes with `Range: bytes=N-` and won't play without
    it); anything else is the full body with Accept-Ranges advertised."""
    rec = owned_recording_or_404(db, user, recording_id)
    chunks = list(
        db.scalars(
            select(RecordingChunk)
            .where(RecordingChunk.recording_id == recording_id)
            .order_by(RecordingChunk.seq)
        )
    )
    if not chunks:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "audio has been deleted")
    data = b"".join(c.audio for c in chunks)
    m = _RANGE_RE.fullmatch(request.headers.get("range", "").strip())
    if m is not None:
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else len(data) - 1
        end = min(end, len(data) - 1)
        if start >= len(data) or start > end:
            # unsatisfiable — refuse honestly (never a silently mislabeled full body)
            return Response(
                status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
                headers={"Content-Range": f"bytes */{len(data)}"},
            )
        return Response(
            content=data[start : end + 1],
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=rec.mime_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{len(data)}",
                "Accept-Ranges": "bytes",
            },
        )
    return Response(content=data, media_type=rec.mime_type, headers={"Accept-Ranges": "bytes"})


def _seg_out(s: TranscriptSegment) -> "SegmentOut":
    return SegmentOut(
        id=s.id, seq=s.seq, start_ms=s.start_ms, end_ms=s.end_ms,
        text=s.text, speaker=s.speaker, edited=s.edited_at is not None,
    )


@router.get("/v1/recordings/{recording_id}/segments", response_model=list[SegmentOut])
def list_segments(
    recording_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> list[SegmentOut]:
    owned_recording_or_404(db, user, recording_id)
    rows = db.scalars(
        select(TranscriptSegment)
        .where(TranscriptSegment.recording_id == recording_id)
        .order_by(TranscriptSegment.seq)
    )
    return [_seg_out(s) for s in rows]


@router.patch("/v1/segments/{segment_id}", response_model=SegmentOut)
def patch_segment(
    segment_id: uuid.UUID,
    body: SegmentPatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> SegmentOut:
    """Edit OVERWRITES the machine text (spec §3) — the therapist making the source true
    before anything grounds against it. edited_at marks it as clinician-corrected."""
    seg = db.get(TranscriptSegment, segment_id)
    if seg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "segment not found")
    owned_recording_or_404(db, user, seg.recording_id)
    from sqlalchemy import func as sa_func

    seg.text = body.text
    seg.edited_at = sa_func.now()
    db.add(seg)
    db.commit()
    db.refresh(seg)
    return _seg_out(seg)


@router.post("/v1/recordings/{recording_id}/approve", response_model=RecordingOut)
def approve_recording(
    recording_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> RecordingOut:
    """The audio-purge gate (spec §4): 'I've verified this is what was said; the recording has
    served its purpose.' Deletes every chunk — audio never outlives the review window."""
    rec = owned_recording_or_404(db, user, recording_id)
    if rec.status != "ready_for_review":
        raise HTTPException(status.HTTP_409_CONFLICT, "transcript is not awaiting review")
    for chunk in db.scalars(
        select(RecordingChunk).where(RecordingChunk.recording_id == recording_id)
    ):
        db.delete(chunk)
    rec.status = "approved"
    db.add(rec)
    # C-1: approval is the moment the transcript becomes a generation source — stamp the
    # activity so sign() can purge transcript-derived residue and the Tier-1 cloud pin
    # (NFR-SEC-1) keeps holding even after this recording row itself is purged. One-way:
    # a later discard does NOT unset it (the draft was already generated from it).
    activity = db.get(Activity, rec.activity_id)
    if activity is not None:
        activity.transcript_derived = True
        db.add(activity)
    db.add(AuditEvent(action="recording_approved", target=str(rec.activity_id), actor=user.username))
    db.commit()
    db.refresh(rec)
    return _out(rec, db)


@router.delete("/v1/recordings/{recording_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_recording(
    recording_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> None:
    """Discard: recording + chunks + segments, gone. Also clears the note's model-audit
    trail (it may contain the transcript verbatim, copied into the generation prompt) —
    otherwise GET .../audit would keep serving session content the therapist just destroyed.
    Distinct from approve (which keeps the transcript). Allowed in any RECORDING state
    (pending, ready-for-review, approved) — the therapist can always destroy session data
    early. NOT allowed once the note itself is signed: this endpoint stamps
    `discarded_at_review`, meaning "destroyed before she reviewed and signed"; discarding a
    KEPT recording after sign would misdate a post-sign deletion as a pre-sign one. Post-sign
    deletion has its own, honestly-labeled path: `DELETE /v1/activities/{id}/source/transcript`
    (and the per-client bulk delete), which stamp `deleted_on_demand`."""
    rec = owned_recording_or_404(db, user, recording_id)
    activity = db.get(Activity, rec.activity_id)
    if activity is not None and activity.status != "draft":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "recording can only be discarded while its note is a draft"
        )
    if activity is not None:
        activity.model_audit = None
        # Discard leaves no other trace on the activity: transcript_derived is set only by
        # approve and is deliberately one-way. Without this stamp, a recording she made and
        # destroyed is indistinguishable at sign from one that was never made, and the panel
        # would render "this note has no recording" over a deliberate deletion.
        stamp_retention(activity, "transcript", "discarded_at_review")
        db.add(activity)
    db.add(AuditEvent(action="recording_discarded", target=str(rec.activity_id), actor=user.username))
    db.delete(rec)  # ORM cascade delete-orphan removes chunks + segments
    db.commit()
