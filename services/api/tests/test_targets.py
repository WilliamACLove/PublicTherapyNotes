# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from app.generation.targets import build_target, is_claude_model, is_cloud_model


def test_is_cloud_model_matches_suffixes():
    assert is_cloud_model("gpt-oss:120b-cloud")
    assert is_cloud_model("something:cloud")
    assert not is_cloud_model("gemma4:12b-mlx")


def test_cloud_model_carries_entities_and_tier3():
    t = build_target("gpt-oss:120b-cloud", "session_note",
                     {"name": "Jordan Vance", "identifier": "M1", "date_of_birth": None})
    assert t.minimum_inference_tier == 3
    assert "Jordan Vance" in t.known_entities
    assert t.provider == "local"        # api never names a cloud provider
    assert t.activity_type == "session_note"


def test_local_model_no_entities_tier1():
    t = build_target("gemma4:12b-mlx", "session_note",
                     {"name": "Jordan Vance", "identifier": "M1", "date_of_birth": None})
    assert t.minimum_inference_tier == 1
    assert t.known_entities == []


def test_payload_fields_shape():
    t = build_target("gpt-oss:120b-cloud", "session_note", {"name": "A", "identifier": "B", "date_of_birth": None})
    body = t.payload_fields()
    assert body["model"] == "gpt-oss:120b-cloud"
    assert body["provider"] == "local"
    assert body["minimum_inference_tier"] == 3
    assert body["activity_type"] == "session_note"
    assert "A" in body["known_entities"]
    assert "prompt" not in body  # prompt is added per-call by the pipeline


def test_is_claude_model_prefix_only():
    assert is_claude_model("claude-opus-4-8")
    assert is_claude_model("claude-sonnet-5")
    assert not is_claude_model("gemma4:12b-mlx")
    assert not is_claude_model("gpt-oss:120b-cloud")


def test_is_cloud_model_includes_claude():
    assert is_cloud_model("claude-opus-4-8")   # cloud-bound -> attach known_entities


def test_claude_model_carries_entities_and_tier4():
    t = build_target("claude-opus-4-8", "session_note",
                     {"name": "Jordan Vance", "identifier": "M1", "date_of_birth": None})
    assert t.minimum_inference_tier == 4     # the direct Claude API = Tier 4 (Standard cloud)
    assert "Jordan Vance" in t.known_entities
    assert t.provider == "local"             # api never names a cloud provider
    assert t.activity_type == "session_note"


def test_ollama_cloud_model_still_tier3():
    # the suffix-tagged cloud path is unchanged.
    t = build_target("gpt-oss:120b-cloud", "session_note",
                     {"name": "A", "identifier": "B", "date_of_birth": None})
    assert t.minimum_inference_tier == 3
