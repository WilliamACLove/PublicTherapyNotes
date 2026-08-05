# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import asyncio

import httpx
import pytest
import respx
from conftest import _env

from app.config import settings
from app.generation import pipeline


@respx.mock
def test_stream_two_pass_captures_gateway_headers():
    # three infer calls: modalities, engagement, synthesis(with headers)
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
        _env("m"),
        _env("e"),
        _env("note body", headers={
            "X-TN-Tier": "1", "X-TN-Provider": "local",
            "X-TN-Egress": "false", "X-TN-Anonymization": "not_applicable_local",
        }),
    ])
    headers: dict[str, str] = {}

    async def run():
        return "".join([p async for p in pipeline.stream_two_pass("in", "ctx", "PIRP", headers_out=headers)])

    body = asyncio.run(run())
    assert "note body" in body
    assert headers["X-TN-Tier"] == "1"
    assert headers["X-TN-Provider"] == "local"
    assert headers["X-TN-Egress"] == "false"
    assert headers["X-TN-Anonymization"] == "not_applicable_local"


@respx.mock
def test_stream_two_pass_stamps_user_scope_on_infer():
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
        _env("m"),
        _env("e"),
        _env("note body", headers={"X-TN-Tier": "1", "X-TN-Provider": "local"}),
    ])

    async def run():
        return "".join([p async for p in pipeline.stream_two_pass(
            "in", "ctx", "PIRP", user_scope="user-xyz")])

    asyncio.run(run())
    for call in route.calls:
        assert call.request.headers.get("X-TN-User-Scope") == "user-xyz"


@respx.mock
def test_complete_stamps_user_scope_on_infer():
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("verdict: yes\nconfidence: high"))
    asyncio.run(pipeline.complete("judge prompt", user_scope="user-xyz"))
    assert route.calls.last.request.headers.get("X-TN-User-Scope") == "user-xyz"


@respx.mock
def test_pipeline_omits_scope_header_when_unscoped():
    route = respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        return_value=_env("x"))
    asyncio.run(pipeline.complete("p"))          # no user_scope
    assert route.calls.last.request.headers.get("X-TN-User-Scope") is None


# The Pass-1 half of the egress-failure receipt (2026-08-01). A modalities/engagement call
# egresses the note exactly as synthesis does, but only synthesis reported into `headers_out`
# — so a run that died in Pass 1 looked, from the api, identical to one where nothing ever
# left, and the note went on to claim "No model ran on this version."
@respx.mock
def test_pass_one_reports_egress_even_when_the_run_dies_before_synthesis():
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(side_effect=[
        _env("m", headers={
            "X-TN-Tier": "4", "X-TN-Provider": "anthropic",
            "X-TN-Egress": "true", "X-TN-Anonymization": "applied",
            "X-TN-Entities-Redacted": "3",
        }),
        httpx.ConnectError("the second analysis call never lands"),
    ])
    headers: dict[str, str] = {}

    async def run():
        return "".join([p async for p in pipeline.stream_two_pass(
            "in", "ctx", "PIRP", headers_out=headers)])

    with pytest.raises(httpx.ConnectError):
        asyncio.run(run())

    # The note had already left with the first analysis call. The caller must be able to see it.
    assert headers["X-TN-Egress"] == "true"
    assert headers["X-TN-Provider"] == "anthropic"
    assert headers["X-TN-Entities-Redacted"] == "3"


# The mirror of the above, and the reason the api may treat these headers as a POSITIVE signal:
# a run that never got an answer from the gateway leaves the dict empty, so "nothing left" is
# read from the absence of a claim rather than asserted by one.
@respx.mock
def test_a_gateway_that_never_answers_leaves_no_egress_claim():
    respx.post(f"{settings.gateway_base_url}/v1/infer").mock(
        side_effect=httpx.ConnectError("gateway unreachable")
    )
    headers: dict[str, str] = {}

    async def run():
        return "".join([p async for p in pipeline.stream_two_pass(
            "in", "ctx", "PIRP", headers_out=headers)])

    with pytest.raises(httpx.ConnectError):
        asyncio.run(run())
    assert headers == {}
