# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The per-generation inference target (M1.1b-2, model-primary).

The api forwards an opaque `model` string; the gateway derives provider/tier from the
model tag. This module carries the model + the api-side decisions that ride with it:
whether to attach known_entities (a SAFETY floor — attach whenever the model is
cloud-tagged; over-attaching on a request the gateway routes local is harmless) and the
tier floor that permits the chosen model's tier. It names NO provider (boundary-clean):
`provider` is always "local", and the only model inspection is a suffix check."""

from dataclasses import dataclass, field

from app.generation.entities import client_known_entities

# Cloud-egress model-tag suffixes. Kept in sync with the gateway's
# `settings.cloud_model_tag_suffixes` by value (the api may not import gateway code).
CLOUD_MODEL_TAG_SUFFIXES: tuple[str, ...] = (":cloud", "-cloud")
# The direct Claude API's models carry NO cloud suffix — they are claude-*. A plain prefix
# test, boundary-clean (the api names no provider; "claude" is a legal substring here).
CLAUDE_MODEL_PREFIX: str = "claude-"

# A cloud-tagged (suffix) model implies consent to Tier 3; a claude-* model implies Tier 4
# (Standard cloud). Generalizes when the gateway advertises each model's real tier.
CLOUD_INFERENCE_TIER = 3
CLAUDE_INFERENCE_TIER = 4
LOCAL_INFERENCE_TIER = 1


def is_claude_model(model: str) -> bool:
    return model.startswith(CLAUDE_MODEL_PREFIX)


def is_cloud_model(model: str) -> bool:
    """Cloud-bound (⇒ attach known_entities): a cloud SUFFIX tag OR a claude-* model."""
    return is_claude_model(model) or any(model.endswith(s) for s in CLOUD_MODEL_TAG_SUFFIXES)


def _cloud_inference_tier(model: str) -> int:
    """The tier a cloud-bound model consents to: claude-* ⇒ 4, suffix-tagged ⇒ 3."""
    return CLAUDE_INFERENCE_TIER if is_claude_model(model) else CLOUD_INFERENCE_TIER


@dataclass(frozen=True)
class GenerationTarget:
    model: str
    minimum_inference_tier: int
    provider: str = "local"
    known_entities: list[str] = field(default_factory=list)
    activity_type: str | None = None

    def payload_fields(self) -> dict:
        """The /v1/infer json fields this target contributes (prompt is added per call)."""
        return {
            "model": self.model,
            "provider": self.provider,
            "minimum_inference_tier": self.minimum_inference_tier,
            "known_entities": self.known_entities,
            "activity_type": self.activity_type,
        }


def build_target(model: str, activity_type: str | None, client: dict) -> GenerationTarget:
    if is_cloud_model(model):
        return GenerationTarget(
            model=model,
            minimum_inference_tier=_cloud_inference_tier(model),
            known_entities=client_known_entities(client),
            activity_type=activity_type,
        )
    return GenerationTarget(
        model=model,
        minimum_inference_tier=LOCAL_INFERENCE_TIER,
        known_entities=[],
        activity_type=activity_type,
    )


def local_target(model: str) -> GenerationTarget:
    """A local, non-egress target (tier 1, no entities) for callers that never egress."""
    return GenerationTarget(model=model, minimum_inference_tier=LOCAL_INFERENCE_TIER)
