# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

EXPECTED = {"client", "activity", "treatment_goal", "audit_event", "quotation_verification", "tier_policy"}


def test_all_tables_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert EXPECTED.issubset(set(insp.get_table_names()))


def test_pgvector_extension_installed(migrated_db):
    eng = create_engine(migrated_db)
    with eng.connect() as c:
        result = c.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).fetchone()
    assert result is not None


def test_activity_has_minimum_inference_tier_column(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"] for c in insp.get_columns("activity")}
    assert "minimum_inference_tier" in cols


def test_client_has_all_clinical_fields(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"] for c in insp.get_columns("client")}
    for f in [
        "presenting_concerns",
        "relevant_history",
        "presenting_symptoms",
        "insurance_diagnosis",
        "strengths",
        "obstacles",
        "long_term_goals",
        "short_term_goals",
        "cultural_factors",
        "risk_assessment",
        "additional_notes",
    ]:
        assert f in cols


def test_mindmap_connection_table_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert "mindmap_connection" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("mindmap_connection")}
    assert {"id", "from_node_id", "to_node_id", "ai_suggested", "ai_reasoning", "state", "created_at"} <= cols
    uniques = insp.get_unique_constraints("mindmap_connection")
    assert any(set(u["column_names"]) == {"from_node_id", "to_node_id"} for u in uniques)


def test_mindmap_node_has_position_columns(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"] for c in insp.get_columns("mindmap_node")}
    assert {"pos_x", "pos_y"} <= cols


def test_mindmap_reinforcement_table_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert "mindmap_reinforcement" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("mindmap_reinforcement")}
    assert {
        "id", "target_node_id", "source_activity_id", "quote",
        "verification_stage", "verification_confidence", "ai_reasoning", "state", "created_at",
    } <= cols


def test_client_has_mindmap_framework_column(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"] for c in insp.get_columns("client")}
    assert "mindmap_framework" in cols


def test_mindmap_node_has_origin_and_nullable_source(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"]: c for c in insp.get_columns("mindmap_node")}
    assert "origin" in cols
    assert cols["source_activity_id"]["nullable"] is True


def test_activity_has_transcript_derived_column(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"]: c for c in insp.get_columns("activity")}
    assert "transcript_derived" in cols
    assert cols["transcript_derived"]["nullable"] is False


def test_client_consent_table_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert "client_consent" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("client_consent")}
    assert {"id", "client_id", "method", "template_version", "attested_by", "attested_at", "revoked_at"} <= cols


def test_session_recording_table_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert "session_recording" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("session_recording")}
    assert {"id", "activity_id", "status", "mime_type", "error_detail", "started_at", "finalized_at"} <= cols


def test_recording_chunk_table_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert "recording_chunk" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("recording_chunk")}
    assert {"id", "recording_id", "seq", "audio", "size_bytes", "created_at"} <= cols


def test_transcript_segment_table_created(migrated_db):
    insp = inspect(create_engine(migrated_db))
    assert "transcript_segment" in insp.get_table_names()
    cols = {c["name"] for c in insp.get_columns("transcript_segment")}
    assert {
        "id", "recording_id", "seq", "start_ms", "end_ms", "text",
        "speaker", "speaker_confidence", "asr_confidence", "edited_at", "created_at",
    } <= cols


def test_app_user_has_retention_defaults(migrated_db):
    insp = inspect(create_engine(migrated_db))
    cols = {c["name"]: c for c in insp.get_columns("app_user")}
    assert "retain_therapist_source" in cols
    assert "retain_transcript" in cols
    # workspace defaults are NOT NULL — the resolver's terminal fallback must always exist
    assert cols["retain_therapist_source"]["nullable"] is False
    assert cols["retain_transcript"]["nullable"] is False


def test_client_and_activity_retention_overrides_are_nullable(migrated_db):
    """NULL means 'inherit' at both override levels — so they MUST be nullable."""
    insp = inspect(create_engine(migrated_db))
    for table in ("client", "activity"):
        cols = {c["name"]: c for c in insp.get_columns(table)}
        for name in ("retain_therapist_source", "retain_transcript"):
            assert name in cols, f"{table}.{name} missing"
            assert cols[name]["nullable"] is True, f"{table}.{name} must be nullable"


def test_retention_defaults_reproduce_todays_behavior(migrated_db):
    """D1/D2: therapist material kept, transcript purged — the server_defaults must say so."""
    eng = create_engine(migrated_db)
    with eng.connect() as c:
        c.execute(text(
            "INSERT INTO app_user (id, username, password_hash) "
            "VALUES (gen_random_uuid(), 'retention-default-probe', 'x')"
        ))
        c.commit()
        row = c.execute(text(
            "SELECT retain_therapist_source, retain_transcript FROM app_user "
            "WHERE username='retention-default-probe'"
        )).fetchone()
    assert row == (True, False)


# The migration-HISTORY tests (the 0018 preset rename) are not carried into the public
# snapshot: its schema ships as one squashed migration, so there is no rename to observe.
# Everything above asserts the END STATE and holds either way.
