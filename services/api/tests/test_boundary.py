# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import pathlib

API_SRC = pathlib.Path(__file__).resolve().parents[1] / "app"
FORBIDDEN = ["openai", "anthropic", "ollama", "11434", "api.openai.com", "api.anthropic.com"]


def test_api_has_no_direct_model_path():
    """The api may reach inference ONLY through the gateway. No provider SDK,
    no model endpoint, no Ollama reference may appear in api source."""
    offenders = []
    for path in API_SRC.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        text = path.read_text().lower()
        for token in FORBIDDEN:
            if token in text:
                offenders.append(f"{path.name}: '{token}'")
    assert not offenders, f"api must not reference model providers directly: {offenders}"


def test_api_config_exposes_only_gateway_not_a_model_endpoint():
    from app.config import settings

    assert hasattr(settings, "gateway_base_url")
    assert not hasattr(settings, "ollama_base_url")
    assert not hasattr(settings, "openai_api_key")
