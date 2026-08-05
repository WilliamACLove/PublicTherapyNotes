# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.generation.formats import EXPOSED_FORMATS


class ClientCreate(BaseModel):
    identifier: str
    name: str = ""
    gender: str = ""
    date_of_birth: date | None = None
    start_of_care: date | None = None
    presenting_concerns: str = ""
    relevant_history: str = ""
    presenting_symptoms: str = ""
    insurance_diagnosis: str = ""
    strengths: str = ""
    obstacles: str = ""
    long_term_goals: str = ""
    short_term_goals: str = ""
    cultural_factors: str = ""
    risk_assessment: str = ""
    additional_notes: str = ""


class ClientProfileUpdate(BaseModel):
    identifier: str | None = None
    name: str | None = None
    gender: str | None = None
    date_of_birth: date | None = None
    start_of_care: date | None = None
    presenting_concerns: str | None = None
    relevant_history: str | None = None
    presenting_symptoms: str | None = None
    insurance_diagnosis: str | None = None
    strengths: str | None = None
    obstacles: str | None = None
    long_term_goals: str | None = None
    short_term_goals: str | None = None
    cultural_factors: str | None = None
    risk_assessment: str | None = None
    additional_notes: str | None = None


class ClientOut(ClientCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    mindmap_framework: str = "narrative5"
    # Session-source retention overrides. None = inherit the workspace default.
    retain_therapist_source: bool | None = None
    retain_transcript: bool | None = None
    #: NULL = active. Archive hides the client from the list; it destroys nothing.
    archived_at: datetime | None = None


class MindmapFrameworkUpdate(BaseModel):
    framework: str


class RetentionDefaults(BaseModel):
    """The workspace-level session-source retention defaults for the current user."""

    model_config = ConfigDict(from_attributes=True)
    retain_therapist_source: bool
    retain_transcript: bool


class RetentionDefaultsUpdate(BaseModel):
    """Partial update; omitted fields are unchanged. Not nullable — the workspace default is
    the terminal fallback of the resolution chain and must always have a value."""

    retain_therapist_source: bool | None = None
    retain_transcript: bool | None = None


class ClientRetentionUpdate(BaseModel):
    """Per-client override. An explicit `null` means 'inherit the workspace default' and is
    distinct from omitting the field, which leaves the current value alone."""

    retain_therapist_source: bool | None = None
    retain_transcript: bool | None = None


class ActivityRetentionUpdate(BaseModel):
    """Per-session override. An explicit `null` means 'inherit the client setting, then the
    workspace default' and is distinct from omitting the field, which leaves the current
    value alone. Same semantics as ClientRetentionUpdate, one level down."""

    retain_therapist_source: bool | None = None
    retain_transcript: bool | None = None


class ChainPosition(BaseModel):
    """1-indexed position of this note within its amendment chain, oldest first."""

    position: int
    length: int


class SourceSegmentView(BaseModel):
    """One retained transcript line. `corrected` is `TranscriptSegment.edited_at is not None` —
    the same flag TranscriptReview renders as "corrected by you". It is carried into the retained
    record because the archive must not read as one undifferentiated block of "what was said"
    when part of it is "what she determined was said"."""

    text: str
    corrected: bool


class SourceSideView(BaseModel):
    """One source's state on one note. `present` is read from disk; `outcome` only ever
    explains an absence, and is None for notes signed before the stamp existed."""

    present: bool
    outcome: str | None = None
    at: str | None = None
    scope: str  # "chain" (therapist material) | "activity" (transcript)
    text: str | None = None
    segments: list[SourceSegmentView] = []
    #: The per-session override itself (`Activity.retain_therapist_source` /
    #: `.retain_transcript`) — distinct from `present`/`outcome`, which describe what
    #: actually happened. `None` means inherit; this is the only place a component can read
    #: the current override to set a radio's initial state (`ActivityOut` doesn't expose it,
    #: and this endpoint is otherwise read-only, so nothing else could serve it).
    override: bool | None = None
    #: 1-indexed chain positions holding a recording. A recording binds to ONE version, so an
    #: amendment uses this to name where it actually lives instead of implying none exists.
    held_by_versions: list[int] = []


class SourceView(BaseModel):
    chain: ChainPosition
    therapist_source: SourceSideView
    transcript: SourceSideView


class SourceCount(BaseModel):
    kept: int
    total: int


class ClientSourceSummary(BaseModel):
    """Counts over this client's SIGNED and AMENDED notes. Drafts are excluded."""

    therapist_source: SourceCount
    transcript: SourceCount


class LoginIn(BaseModel):
    username: str
    password: str


class ActivityCreate(BaseModel):
    client_id: uuid.UUID
    type: str
    format: str
    inputs: dict = {}

    @field_validator("format")
    @classmethod
    def _format_must_be_exposed(cls, v: str) -> str:
        if v not in EXPOSED_FORMATS:
            raise ValueError(f"format must be one of {EXPOSED_FORMATS}")
        return v


class ActivityUpdate(BaseModel):
    final_content: str | None = None
    # M2b-1: the recorded-session flow creates the activity at record-START with empty
    # inputs.text; generate persists the typed capture onto that SAME activity via PUT
    # inputs (draft-only, same as final_content — see the handler in app/activities.py).
    inputs: dict | None = None


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    type: str
    status: str
    inputs: dict | None = None
    ai_draft: str | None = None
    final_content: str | None = None
    provenance: dict | None = None
    verification: dict | None = None
    safety: dict | None = None
    format: str | None = None
    minimum_inference_tier: int
    # M2b-1 fix wave: True once an approved session transcript fed this note's generation
    # (survives sign/amend). The web mindmap picker reads it to keep the cloud pin honest.
    transcript_derived: bool = False
    #: Retention slice 3: can an amendment of this note be checked against the material it was
    #: written from? `None` means "not computed on this response" — only `GET /activities/{id}`
    #: populates it. The UI renders its notice on an explicit `False` and on nothing else, so an
    #: uncomputed value can never read as a reassurance (spec §5, "absent makes no claim").
    amend_checkable: bool | None = None
    created_at: datetime
    updated_at: datetime


class ModelAuditCall(BaseModel):
    label: str
    egress: bool
    provider: str
    tier: int
    sent: str
    response: str
    raw_response: str | None = None
    substitutions: list[dict] = []
    entities_redacted: int = 0


class ModelAuditView(BaseModel):
    # "available" — calls are populated.
    # "cleared" — the note was signed; the audit was purged at sign, as the note's own
    #   provenance says it would be.
    # "unavailable" — still a draft, but no audit is stored (never generated, or its source was
    #   deleted on demand). Distinct from "cleared" because the server cannot vouch for WHY
    #   nothing is stored, and "cleared ... when signed" would name an event that never
    #   happened on a note that's never been signed.
    status: str
    calls: list[ModelAuditCall] = []


class MindmapNodeGroundingOut(BaseModel):
    quote: str
    session_date: str | None = None
    verification_stage: str


class SourceAbsence(BaseModel):
    """Why a node's grounding quote is gone. Deliberately coarse — "deleted" or "unknown", never
    which act or when: a node's groundings can span sessions via reinforcement-confirm, so once
    every quote is purged there is no record of which purge removed the last one. See
    `app.retention.source_absence` for the full rationale. The precise act and date live on the
    note's own Source material panel, not here."""

    reason: str  # deleted | unknown


class MindmapNodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    category: str
    ai_label: str
    clinician_label: str | None
    state: str
    origin: str = "ai"
    quote: str
    verification_stage: str
    pos_x: float | None = None
    pos_y: float | None = None
    source_activity_id: uuid.UUID | None = None
    session_date: str | None = None
    session_count: int = 1
    groundings: list[MindmapNodeGroundingOut] = []
    #: Populated ONLY when an AI-suggested node has no surviving grounding quote. None for a
    #: clinician-authored node (it never had one) and for a node whose quote survives.
    source_absence: SourceAbsence | None = None


class MindmapProvenance(BaseModel):
    """Slice 5c: the aggregate egress summary for a mindmap generation (the two model calls).
    Plain config/telemetry, not PHI. Matches the frontend Provenance shape."""
    egress: bool
    provider: str
    tier: int
    entities_redacted: int


class MindmapGenerateOut(BaseModel):
    nodes: list[MindmapNodeOut]
    provenance: MindmapProvenance


class MindmapManualNodeCreate(BaseModel):
    category: str
    label: str


class MindmapManualConnectionCreate(BaseModel):
    from_node_id: uuid.UUID
    to_node_id: uuid.UUID


class MindmapNodePatch(BaseModel):
    state: str | None = None          # unconfirmed|confirmed|dismissed
    clinician_label: str | None = None
    category: str | None = None
    pos_x: float | None = None        # normalized [0,1] graph position (Slice 3)
    pos_y: float | None = None


class MindmapConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    from_node_id: uuid.UUID
    to_node_id: uuid.UUID
    from_label: str
    to_label: str
    ai_reasoning: str
    ai_suggested: bool
    state: str


class MindmapConnectionPatch(BaseModel):
    state: str          # confirmed|rejected


class MindmapReinforcementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    target_node_id: uuid.UUID
    target_label: str
    category: str
    quote: str
    ai_reasoning: str
    verification_stage: str
    session_date: str | None = None
    state: str


class MindmapReinforcementPatch(BaseModel):
    state: str          # confirmed|rejected


# --- M2b-1 consent (FR-CAP-7) ---
class ConsentCreate(BaseModel):
    method: Literal["verbal", "written_on_file"]


class ConsentStatusOut(BaseModel):
    active: bool
    method: str | None = None
    template_version: str | None = None
    attested_at: datetime | None = None


# --- M2b-1 recording lifecycle ---
class RecordingCreate(BaseModel):
    # Bounded + audio-only: the mime type round-trips into playback Content-Type headers,
    # so an arbitrary string here is both a column-width risk and a header-content smell.
    mime_type: str = Field("audio/webm", max_length=64)

    @field_validator("mime_type")
    @classmethod
    def _must_be_audio(cls, v: str) -> str:
        if not v.startswith("audio/"):
            raise ValueError("mime_type must be an audio/* type")
        return v


class RecordingOut(BaseModel):
    id: uuid.UUID
    activity_id: uuid.UUID
    status: str
    mime_type: str
    started_at: datetime
    finalized_at: datetime | None = None
    error_detail: str | None = None
    segment_count: int = 0


class SegmentOut(BaseModel):
    id: uuid.UUID
    seq: int
    start_ms: int
    end_ms: int
    text: str
    speaker: str | None = None  # M2b-2 diarization slot — always null in M2b-1
    edited: bool = False


class SegmentPatch(BaseModel):
    text: str
