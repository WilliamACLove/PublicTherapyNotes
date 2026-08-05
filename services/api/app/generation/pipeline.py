# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Two-pass generation orchestrator.

A plain async pipeline (not LangGraph — the pipeline is linear, and LangGraph
is deferred until a graph actually branches). Pass 1 runs two silent,
non-streamed analysis calls (therapeutic modalities, client engagement);
Pass 2 runs a single streamed synthesis call that assembles the final note.
All three calls go through the M0 gateway (`settings.gateway_base_url`
`/v1/infer`, provider `local`, tier 1) — this module is the only egress
point and must never reference a provider/model endpoint directly.
"""

import json
from collections.abc import AsyncIterator

import httpx

from app.config import settings
from app.generation.context import provenance_map, strip_think
from app.generation.prompts import engagement_prompt, modalities_prompt, synthesis_prompt
from app.generation.targets import GenerationTarget

_OPEN = "<think>"
_CLOSE = "</think>"

_TIMEOUT = httpx.Timeout(connect=10.0, read=None, write=10.0, pool=10.0)

_TN_HEADERS = ("X-TN-Tier", "X-TN-Provider", "X-TN-Egress", "X-TN-Anonymization", "X-TN-Entities-Redacted")


def _apply_meta(obj: dict, meta_out: dict | None) -> None:
    if meta_out is None:
        return
    for k in ("masked_prompt", "raw_response", "substitutions"):
        if k in obj:
            meta_out[k] = obj[k]


def _infer_body(prompt: str, target: GenerationTarget | None) -> dict:
    """Build the /v1/infer json. A None target is today's local, Tier-1 request (byte-identical)."""
    if target is None:
        return {"prompt": prompt, "minimum_inference_tier": 1, "provider": "local"}
    return {"prompt": prompt, **target.payload_fields()}


def _scope_headers(user_scope: str) -> dict | None:
    """The X-TN-User-Scope header for a gateway call, or None when unscoped (direct/test
    calls resolve the .env deployment key only — the gateway's defined empty-scope path)."""
    return {"X-TN-User-Scope": user_scope} if user_scope else None


def _record_call(*, label: str, prompt: str, meta: dict, response: str) -> dict:
    """Build one ModelAuditCall from a call's prompt, the parsed meta, and the response.
    `sent` is the masked payload for a cloud egress, else the raw prompt (local = what was sent)."""
    egress = str(meta.get("X-TN-Egress", "false")).strip().lower() == "true"
    masked = meta.get("masked_prompt")
    return {
        "label": label,
        "egress": egress,
        "provider": meta.get("X-TN-Provider", "local"),
        "tier": int(meta.get("X-TN-Tier", "1")),
        "sent": masked if (egress and masked is not None) else prompt,
        "response": response,
        "raw_response": meta.get("raw_response"),
        "substitutions": meta.get("substitutions") or [],
        "entities_redacted": int(meta.get("X-TN-Entities-Redacted", "0")),
    }


async def _gateway_text(prompt: str, target: GenerationTarget | None = None, user_scope: str = "",
                        meta_out: dict | None = None, audit: list | None = None, label: str = "",
                        headers_out: dict | None = None) -> str:
    """Non-streamed: run one inference and return the full text (Pass-1 / judge / safety).

    Parses the /v1/infer NDJSON envelope: accumulates `chunk` text, records `meta` fields
    (masked_prompt/raw_response/substitutions) and the X-TN-* headers into `meta_out` when given.
    Stripped of `<think>` before returning (unchanged). When `audit` is a list, appends one
    `ModelAuditCall` record (see `_record_call`) for this call.

    `headers_out` receives the SAME X-TN-* provenance headers as `_gateway_stream`'s, and exists
    for one reason: a Pass-1 analysis call egresses the note just as synthesis does, so if the
    run dies in Pass 1 the caller must still be able to see that something left. `meta_out` is
    not a substitute — it also carries `masked_prompt`/`raw_response`, i.e. note text, and
    `headers_out` is persisted onto `activity.provenance`. Keep the two separate."""
    if audit is not None and meta_out is None:
        meta_out = {}
    async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
        r = await http.post(
            f"{settings.gateway_base_url}/v1/infer",
            json=_infer_body(prompt, target), headers=_scope_headers(user_scope),
        )
        r.raise_for_status()
        for k in _TN_HEADERS:
            if k in r.headers:
                if headers_out is not None:
                    headers_out[k] = r.headers[k]
                if meta_out is not None:
                    meta_out[k] = r.headers[k]
        parts: list[str] = []
        for line in r.text.splitlines():
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("type") == "chunk":
                parts.append(obj.get("text", ""))
            elif obj.get("type") == "meta":
                _apply_meta(obj, meta_out)
        text = strip_think("".join(parts))
        if audit is not None:
            audit.append(_record_call(label=label, prompt=prompt, meta=(meta_out or {}), response=text))
        return text


async def _gateway_stream(
    prompt: str, target: GenerationTarget | None = None, headers_out: dict | None = None,
    user_scope: str = "", meta_out: dict | None = None, audit: list | None = None, label: str = "",
) -> AsyncIterator[str]:
    """Streamed: yield response text chunks parsed from the /v1/infer NDJSON envelope.

    `headers_out` still receives the X-TN-* provenance headers (unchanged). `meta_out` (when
    given) additionally receives masked_prompt / raw_response / substitutions from the meta lines.
    NDJSON lines can split across network chunks, so a line buffer reassembles them. When `audit`
    is a list, appends one `ModelAuditCall` record (see `_record_call`) for the whole stream."""
    if audit is not None and meta_out is None:
        meta_out = {}
    collected: list[str] = []
    async with httpx.AsyncClient(timeout=_TIMEOUT) as http, http.stream(
        "POST", f"{settings.gateway_base_url}/v1/infer",
        json=_infer_body(prompt, target), headers=_scope_headers(user_scope),
    ) as r:
        r.raise_for_status()
        for k in _TN_HEADERS:
            if k in r.headers:
                if headers_out is not None:
                    headers_out[k] = r.headers[k]
                if meta_out is not None:
                    meta_out[k] = r.headers[k]
        buf = ""
        async for piece in r.aiter_text():
            buf += piece
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if obj.get("type") == "chunk":
                    text = obj.get("text", "")
                    if text:
                        collected.append(text)
                        yield text
                elif obj.get("type") == "meta":
                    _apply_meta(obj, meta_out)
        line = buf.strip()
        if line:
            obj = json.loads(line)
            if obj.get("type") == "chunk" and obj.get("text"):
                collected.append(obj["text"])
                yield obj["text"]
            elif obj.get("type") == "meta":
                _apply_meta(obj, meta_out)
    if audit is not None:
        audit.append(_record_call(label=label, prompt=prompt, meta=(meta_out or {}),
                                  response="".join(collected)))


async def _analyses(user_input: str, client_context: str, target: GenerationTarget | None = None,
                    user_scope: str = "", audit: list | None = None,
                    headers_out: dict | None = None) -> tuple[str, str]:
    """Pass 1: two silent, non-streamed analysis calls, run in call order (modalities then engagement).

    Both report into `headers_out`. On a run that COMPLETES this is invisible — synthesis runs
    last and overwrites every key with its own (each gateway path sets all of `_TN_HEADERS` it
    uses, so no analysis value survives into a successful note's provenance). On a run that
    DIES, it is the whole point: these two calls send the note to the same place synthesis
    would, so without this a Pass-1 failure looked from the api exactly like a run where
    nothing ever left."""
    modalities = await _gateway_text(modalities_prompt(user_input, client_context), target, user_scope,
                                     meta_out={}, audit=audit, label="analysis:modalities",
                                     headers_out=headers_out)
    engagement = await _gateway_text(engagement_prompt(user_input, client_context), target, user_scope,
                                     meta_out={}, audit=audit, label="analysis:engagement",
                                     headers_out=headers_out)
    return modalities, engagement


async def run_two_pass(
    user_input: str, client_context: str, format_id: str,
    target: GenerationTarget | None = None, user_scope: str = "", audit: list | None = None,
) -> AsyncIterator[str]:
    """Run Pass 1 (silent analyses) then Pass 2 (streamed synthesis), yielding cleaned note text.

    Pass-2 output is buffered and stripped of <think>...</think> reasoning blocks before being
    yielded, since a `<think>` block can be split across chunk boundaries and only a full
    accumulation lets the strip be reliable. The api endpoint layer (Task 5) re-chunks this
    cleaned text for a streamed feel to the browser.
    """
    modalities, engagement = await _analyses(user_input, client_context, target, user_scope, audit=audit)
    prompt = synthesis_prompt(user_input, client_context, modalities, engagement, format_id)
    buf = ""
    async for chunk in _gateway_stream(prompt, target, user_scope=user_scope, audit=audit, label="synthesis"):
        buf += chunk
    yield strip_think(buf)


async def collect(
    user_input: str, client_context: str, format_id: str,
    target: GenerationTarget | None = None, user_scope: str = "",
) -> tuple[str, list[dict]]:
    """Run the full two-pass pipeline and return (final_note_text, provenance_map) for persistence."""
    note = "".join([c async for c in run_two_pass(user_input, client_context, format_id, target, user_scope)])
    return note, provenance_map(note, user_input, format_id)


def _suffix_prefix_len(s: str, target: str) -> int:
    """Length of the longest suffix of s that is a (proper) prefix of target."""
    maxk = min(len(s), len(target) - 1)
    for k in range(maxk, 0, -1):
        if s[-k:] == target[:k]:
            return k
    return 0


async def filter_think_stream(chunks: AsyncIterator[str]) -> AsyncIterator[str]:
    """Yield text incrementally with <think>...</think> blocks removed, correct even when
    a tag is split across chunk boundaries.
    """
    pending, inside = "", False
    async for chunk in chunks:
        pending += chunk
        out = []
        while True:
            if not inside:
                i = pending.find(_OPEN)
                if i != -1:
                    out.append(pending[:i])
                    pending = pending[i + len(_OPEN):]
                    inside = True
                    continue
                k = _suffix_prefix_len(pending, _OPEN)
                if k < len(pending):
                    out.append(pending[:len(pending) - k])
                    pending = pending[len(pending) - k:]
                break
            else:
                j = pending.find(_CLOSE)
                if j != -1:
                    pending = pending[j + len(_CLOSE):]
                    inside = False
                    continue
                k = _suffix_prefix_len(pending, _CLOSE)
                pending = pending[len(pending) - k:] if k else ""
                break
        emitted = "".join(out)
        if emitted:
            yield emitted
    if not inside and pending:
        yield pending


async def stream_two_pass(
    user_input: str, client_context: str, format_id: str,
    headers_out: dict | None = None, target: GenerationTarget | None = None,
    user_scope: str = "", audit: list | None = None,
) -> AsyncIterator[str]:
    """Incremental streaming variant: two silent analyses, then Pass-2 streamed with <think>
    filtered live. Populates `headers_out` (if given) from the synthesis response headers.
    """
    modalities, engagement = await _analyses(user_input, client_context, target, user_scope, audit=audit,
                                             headers_out=headers_out)
    prompt = synthesis_prompt(user_input, client_context, modalities, engagement, format_id)
    async for piece in filter_think_stream(
        _gateway_stream(prompt, target, headers_out=headers_out, user_scope=user_scope,
                        audit=audit, label="synthesis")
    ):
        yield piece


async def complete(prompt: str, target: GenerationTarget | None = None, user_scope: str = "",
                   audit: list | None = None, label: str = "") -> str:
    """One-shot local inference via the gateway (Stage-3 grounding judge).

    Local-only, tier 1 — the same egress path as every other model call in this
    module, so the gateway remains the sole egress point (FR-VQ-5).
    """
    return await _gateway_text(prompt, target, user_scope, audit=audit, label=label)
