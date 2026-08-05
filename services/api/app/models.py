# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.crypto import EncryptedBytes, EncryptedDate, EncryptedJSON, EncryptedString
from app.db import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Client(Base):
    __tablename__ = "client"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="RESTRICT"), index=True
    )  # NOT NULL; RESTRICT so a user who still owns clients can't be hard-deleted (PHI
       # never cascade-vanishes with a user row — deactivate the user instead)
    identifier: Mapped[str] = mapped_column(EncryptedString)
    name: Mapped[str] = mapped_column(EncryptedString, default="")
    gender: Mapped[str] = mapped_column(EncryptedString, default="")
    date_of_birth: Mapped[date | None] = mapped_column(EncryptedDate, nullable=True)
    start_of_care: Mapped[date | None] = mapped_column(EncryptedDate, nullable=True)
    presenting_concerns: Mapped[str] = mapped_column(EncryptedString, default="")
    relevant_history: Mapped[str] = mapped_column(EncryptedString, default="")
    presenting_symptoms: Mapped[str] = mapped_column(EncryptedString, default="")
    insurance_diagnosis: Mapped[str] = mapped_column(EncryptedString, default="")
    strengths: Mapped[str] = mapped_column(EncryptedString, default="")
    obstacles: Mapped[str] = mapped_column(EncryptedString, default="")
    long_term_goals: Mapped[str] = mapped_column(EncryptedString, default="")
    short_term_goals: Mapped[str] = mapped_column(EncryptedString, default="")
    cultural_factors: Mapped[str] = mapped_column(EncryptedString, default="")
    risk_assessment: Mapped[str] = mapped_column(EncryptedString, default="")
    additional_notes: Mapped[str] = mapped_column(EncryptedString, default="")
    # Slice 5b: the client's chosen mindmap category framework preset id (config, NOT PHI -> plain).
    mindmap_framework: Mapped[str] = mapped_column(String(32), default="narrative5", server_default="narrative5")
    # Session-source retention override for this client. NULL = inherit the workspace default.
    retain_therapist_source: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    retain_transcript: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Archive, not delete: hides the client from the working list while every signed note
    # stays intact and retrievable. NULL = active. There is no hard delete (see 0017).
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    activities: Mapped[list["Activity"]] = relationship(
        back_populates="client", cascade="all, delete-orphan"
    )


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(32))  # session_note|treatment_plan|recorded_session|assessment|brainstorm
    status: Mapped[str] = mapped_column(
        String(16), default="draft", server_default="draft"
    )  # draft|signed|amended
    inputs: Mapped[dict | None] = mapped_column(EncryptedJSON, nullable=True)
    ai_draft: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)
    final_content: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)
    provenance: Mapped[dict | None] = mapped_column(EncryptedJSON, nullable=True)  # model, paradigm, prompt_version
    model_audit: Mapped[list | None] = mapped_column(EncryptedJSON, nullable=True)
    format: Mapped[str | None] = mapped_column(String(32), nullable=True)
    minimum_inference_tier: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    # M2b-1 fix wave (C-1/C-2): True once an APPROVED session transcript became a generation
    # source for this note (stamped in approve_recording, copied through amend). sign() purges
    # transcript-derived residue off such notes; the Tier-1 cloud pin keys on it after the
    # recording row itself is gone. Never unset — approval is a one-way door.
    transcript_derived: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Per-session retention override. NULL = inherit the client's setting, then the workspace
    # default. Written by the slice-2 source panel / TranscriptReview; the resolver reads all
    # three levels from slice 1 onward.
    retain_therapist_source: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    retain_transcript: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    client: Mapped["Client"] = relationship(back_populates="activities")


class TreatmentGoal(Base):
    __tablename__ = "treatment_goal"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id", ondelete="CASCADE"))
    description: Mapped[str] = mapped_column(EncryptedString, default="")
    horizon: Mapped[str] = mapped_column(
        String(16), default="short", server_default="short"
    )  # short|long
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    actor: Mapped[str] = mapped_column(String(255), default="local-user", server_default="local-user")
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str | None] = mapped_column(String(255), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    egress: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    tier: Mapped[int | None] = mapped_column(Integer, nullable=True)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    anonymization_status: Mapped[str | None] = mapped_column(String(64), nullable=True)


class QuotationVerification(Base):
    __tablename__ = "quotation_verification"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    activity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"))
    claim_text: Mapped[str] = mapped_column(EncryptedString)
    source_ref: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)
    stage: Mapped[str] = mapped_column(String(16))  # exact|tolerant|judge
    result: Mapped[str] = mapped_column(String(16))  # verified|unverified|partial
    confidence: Mapped[str | None] = mapped_column(String(16), nullable=True)


class SafetyDetection(Base):
    __tablename__ = "safety_detection"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    activity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(32))  # one of the six safety categories
    span_text: Mapped[str] = mapped_column(EncryptedString)       # VERBATIM from source (FR-SAFE-3)
    detected_by: Mapped[str] = mapped_column(String(16))  # lexicon|model|both
    in_note: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SafetyFeedback(Base):
    """Therapist over-/under-call feedback on safety detections (M1d.3).

    Write-only signal for CURATED maintainer review — NEVER read by the detector
    (`app.generation.safety`). See the M1d.3 spec's never-auto-suppress rule.

    detection_id is ondelete=CASCADE by design: an over_call row's span_text is a PHI
    snapshot of the source detection, so it must die WITH that detection (no orphaned PHI).
    The snapshot exists for query self-containment (export needs no join), not to survive
    the detection's deletion. Do not change to SET NULL — that would retain PHI after purge."""
    __tablename__ = "safety_feedback"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    activity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # over_call | under_call
    detection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("safety_detection.id", ondelete="CASCADE"), nullable=True
    )
    span_text: Mapped[str] = mapped_column(EncryptedString)  # under_call: missed statement; over_call: snapshot
    category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)


class TierPolicy(Base):
    __tablename__ = "tier_policy"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    scope: Mapped[str] = mapped_column(String(32))  # workspace|client|activity_type
    minimum_inference_tier: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    set_by: Mapped[str] = mapped_column(String(255), default="local-user", server_default="local-user")
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "app_user"  # "user" is reserved in Postgres
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)  # argon2id encoded hash (not PHI; not §D-encrypted)
    display_name: Mapped[str] = mapped_column(String(255), default="", server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Session-source retention (slice 1) — the WORKSPACE default, the terminal fallback of the
    # activity -> client -> user resolution chain, so both are NOT NULL. Config, not PHI: plain
    # columns (see client.mindmap_framework). Defaults reproduce pre-feature behavior exactly —
    # the therapist's own material is kept (it is her professional recollection, and amend's only
    # external anchor), the client's verbatim transcript is purged at sign.
    retain_therapist_source: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    retain_transcript: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuthSession(Base):
    """Server-side auth session. Only the SHA-256 hash of the opaque token is stored.
    Named AuthSession (not Session) so it never shadows SQLAlchemy's `Session`."""
    __tablename__ = "auth_session"  # distinct from the therapy "session" + SQLAlchemy Session
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 hex
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MindmapNode(Base):
    __tablename__ = "mindmap_node"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id", ondelete="CASCADE"), index=True)
    source_activity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("activity.id", ondelete="CASCADE"), index=True, nullable=True
    )
    category: Mapped[str] = mapped_column(String(32))          # one of ALL_CATEGORIES (any framework preset; not PHI)
    # Slice 5d: node authorship tier. "ai" = extracted/suggested by the model (default, existing
    # behavior); "clinician" = written by the therapist (a manual node — no verbatim quote, highest
    # trust). Plain config, NOT PHI.
    origin: Mapped[str] = mapped_column(String(16), default="ai", server_default="ai")
    ai_label: Mapped[str] = mapped_column(EncryptedString)      # AI-suggested framing (PHI)
    clinician_label: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)  # edit (PHI)
    state: Mapped[str] = mapped_column(String(16), default="unconfirmed", server_default="unconfirmed")  # unconfirmed|confirmed|dismissed
    # Therapist-arranged graph position (Slice 3), normalized [0,1]. NOT PHI -> plain columns,
    # never encrypted. Null => never arranged => use the computed default layout client-side.
    pos_x: Mapped[float | None] = mapped_column(Float, nullable=True)
    pos_y: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MindmapNodeGrounding(Base):
    __tablename__ = "mindmap_node_grounding"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mindmap_node.id", ondelete="CASCADE"), index=True)
    # A grounding is a verbatim quote FROM a session — always has a real source activity.
    # A manual (clinician-authored) node never gets a grounding row at all (spec A2), so this
    # stays NOT NULL (do not confuse with MindmapNode.source_activity_id, which IS nullable).
    source_activity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"))
    quote: Mapped[str] = mapped_column(EncryptedString)                       # verbatim span (PHI)
    verification_stage: Mapped[str] = mapped_column(String(16))               # exact|tolerant
    verification_confidence: Mapped[str | None] = mapped_column(String(8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MindmapConnection(Base):
    """Slice 2: an undirected, AI-suggested relationship between two mindmap nodes. Stored
    CANONICALIZED (from_node_id = min(uuid), to_node_id = max(uuid)) with a unique constraint on
    the pair, so 'A<->B' and 'B<->A' are one edge — a rejected pair can never be resurfaced in
    reverse. The confirm gate (state) is the honesty guarantee; connections are NOT quote-grounded.
    Only ai_reasoning is PHI."""
    __tablename__ = "mindmap_connection"
    __table_args__ = (UniqueConstraint("from_node_id", "to_node_id", name="uq_mindmap_connection_pair"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    from_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mindmap_node.id", ondelete="CASCADE"), index=True)
    to_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mindmap_node.id", ondelete="CASCADE"), index=True)
    ai_suggested: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    ai_reasoning: Mapped[str] = mapped_column(EncryptedString)                 # AI interpretation (PHI)
    state: Mapped[str] = mapped_column(String(16), default="suggested", server_default="suggested")  # suggested|confirmed|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MindmapReinforcement(Base):
    """Slice 4b: an AI-suggested claim that a fresh verbatim quote from `source_activity` reinforces
    an EXISTING node (`target_node_id`). The quote is grounded fact; attaching it to the node is
    interpretation → clinician-confirmed (confirm writes a MindmapNodeGrounding on the target; the
    node's asserted label/category/state is NEVER touched) → reject-remembered. Reject-remembered is
    app-level on (target_node_id, quote): the quote is an EncryptedString (non-deterministic Fernet
    ciphertext), so a DB unique constraint on it cannot catch duplicates. Only quote + reasoning are PHI."""
    __tablename__ = "mindmap_reinforcement"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    target_node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mindmap_node.id", ondelete="CASCADE"), index=True)
    # A reinforcement is a claim FROM a session — always has a real source activity. Stays NOT
    # NULL (do not confuse with MindmapNode.source_activity_id, which IS nullable).
    source_activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity.id", ondelete="CASCADE"), index=True
    )
    quote: Mapped[str] = mapped_column(EncryptedString)                       # verbatim span, this session (PHI)
    verification_stage: Mapped[str] = mapped_column(String(16))              # exact|tolerant
    verification_confidence: Mapped[str | None] = mapped_column(String(8), nullable=True)
    ai_reasoning: Mapped[str] = mapped_column(EncryptedString)               # AI interpretation (PHI)
    state: Mapped[str] = mapped_column(String(16), default="suggested", server_default="suggested")  # suggested|confirmed|rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- AI Scribe M2b-1: consent + ephemeral session recording ------------------------------------
# Durable-data doctrine (spec §3/§4): session data — audio chunks and transcript segments — is
# EPHEMERAL. Chunks are deleted at transcript approval; the whole recording (with its segments)
# is deleted at sign-or-delete of the note. Only the signed note is durable.

CONSENT_METHODS = ("verbal", "written_on_file")


class ClientConsent(Base):
    """A therapist's logged attestation of client recording consent (FR-CAP-7). NOT the
    client's signature — the method says what it is. Standing until revoked_at is stamped."""

    __tablename__ = "client_consent"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client.id", ondelete="CASCADE"), index=True
    )
    method: Mapped[str] = mapped_column(String(32))  # verbal | written_on_file (extensible)
    template_version: Mapped[str] = mapped_column(String(32))
    # RESTRICT like Client.owner_id: users are deactivated, never hard-deleted from under records.
    attested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="RESTRICT"))
    attested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SessionRecording(Base):
    """One ambient recording per activity (bound at creation — the transcript can only ever
    land on the activity where recording started, whatever the UI selects later)."""

    __tablename__ = "session_recording"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity.id", ondelete="CASCADE"), unique=True, index=True
    )
    status: Mapped[str] = mapped_column(
        String(24), default="recording", server_default="recording"
    )  # recording|transcribing|ready_for_review|approved|error
    mime_type: Mapped[str] = mapped_column(String(64), default="audio/webm")
    error_detail: Mapped[str | None] = mapped_column(String(64), nullable=True)  # category only, never content
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    chunks: Mapped[list["RecordingChunk"]] = relationship(
        back_populates="recording", cascade="all, delete-orphan", order_by="RecordingChunk.seq"
    )
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="recording", cascade="all, delete-orphan", order_by="TranscriptSegment.seq"
    )


class RecordingChunk(Base):
    """~30s of session audio, Fernet-encrypted at rest. ALL chunks are hard-deleted the moment
    the transcript is approved (spec §4) — audio never outlives the review window."""

    __tablename__ = "recording_chunk"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    recording_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("session_recording.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    audio: Mapped[bytes] = mapped_column(EncryptedBytes)
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    recording: Mapped["SessionRecording"] = relationship(back_populates="chunks")
    __table_args__ = (UniqueConstraint("recording_id", "seq", name="uq_recording_chunk_seq"),)


class TranscriptSegment(Base):
    """One timestamped transcript span. speaker/*_confidence are M2b-2 diarization forward-slots
    (nullable, unused in M2b-1). Text edits OVERWRITE (spec §3) and stamp edited_at. All segments
    are hard-deleted when the note is signed or the draft deleted (spec §4)."""

    __tablename__ = "transcript_segment"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    recording_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("session_recording.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(EncryptedString)
    speaker: Mapped[str | None] = mapped_column(String(32), nullable=True)  # M2b-2
    speaker_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # M2b-2
    asr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)  # M2b-2
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    recording: Mapped["SessionRecording"] = relationship(back_populates="segments")
    __table_args__ = (UniqueConstraint("recording_id", "seq", name="uq_transcript_segment_seq"),)
