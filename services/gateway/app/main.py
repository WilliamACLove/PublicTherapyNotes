# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import json

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.anonymization.eligibility import egress_decision, resolves_to_egress
from app.anonymization.receipt import Receipt
from app.anonymization.scrubber import rehydrate_async, scrub, verify_clean
from app.config import settings
from app.credentials import store as credential_store
from app.discovery import list_models
from app.ollama import stream_generate
from app.providers.registry import select_adapter
from app.tiers import Tier, available_tiers, resolve_local

app = FastAPI(title="TherapyNotes Inference Gateway")

_TIER_LABELS = {
    1: "Local-only (equipment you control)", 2: "Clinician-hosted cloud",
    3: "Enterprise ZDR", 4: "Standard cloud", 5: "Consumer",
}


class InferRequest(BaseModel):
    prompt: str
    minimum_inference_tier: int = Field(default=1, ge=1, le=5)
    provider: str = "local"
    model: str | None = None
    known_entities: list[str] = Field(default_factory=list)
    activity_type: str | None = None


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "gateway"}


@app.get("/v1/tiers")
def tiers(x_tn_user_scope: str | None = Header(default=None)) -> list[dict]:
    avail = available_tiers(x_tn_user_scope or "")
    out = []
    for t in Tier:
        is_avail = t.value in avail
        if is_avail:
            reason = None
        elif t.value == 3:
            reason = "Set OLLAMA_CLOUD_API_KEY to enable."
        elif t.value == 4:
            reason = "Set ANTHROPIC_API_KEY to enable."
        else:
            reason = "Not implemented in this build."
        out.append({"tier": t.value, "label": _TIER_LABELS[t.value],
                    "available": is_avail, "reason": reason})
    return out


@app.get("/v1/models")
async def models(x_tn_user_scope: str | None = Header(default=None)):
    return await list_models(x_tn_user_scope or "")


class CredentialIn(BaseModel):
    provider: str = Field(min_length=1)
    key: str = Field(min_length=1)


@app.post("/v1/credentials")
def set_credential(body: CredentialIn,
                   x_tn_user_scope: str | None = Header(default=None)) -> dict:
    # Write-only: hold a BYOK key for THIS user in RAM (persisted encrypted at rest when a
    # master key is configured). A key must belong to a user -> reject an unscoped write.
    if not x_tn_user_scope:
        raise HTTPException(status_code=400, detail="user scope required")
    credential_store.set(x_tn_user_scope, body.provider, body.key)
    return {"provider": body.provider, "status": "set"}


@app.delete("/v1/credentials/{provider}")
def clear_credential(provider: str,
                     x_tn_user_scope: str | None = Header(default=None)) -> dict:
    if not x_tn_user_scope:
        raise HTTPException(status_code=400, detail="user scope required")
    credential_store.clear(x_tn_user_scope, provider)
    return {"provider": provider, "status": "cleared"}


@app.post("/v1/infer")
def infer(req: InferRequest, x_tn_user_scope: str | None = Header(default=None)):
    scope = x_tn_user_scope or ""
    default_tag = settings.ollama_cloud_model if req.provider == "ollama_cloud" else settings.ollama_model
    resolved_tag = req.model or default_tag

    # --- local (non-egress) path: unchanged behavior ---
    if not resolves_to_egress(req.provider, resolved_tag):
        resolve_local(req.minimum_inference_tier)
        headers = {
            "X-TN-Egress": "false", "X-TN-Tier": "1", "X-TN-Provider": "local",
            "X-TN-Anonymization": "not_applicable_local",
        }
        return StreamingResponse(
            _envelope_local(req.prompt, resolved_tag),
            media_type="application/x-ndjson", headers=headers,
        )

    # --- egress path: the firewall ---
    decision = egress_decision(req.activity_type, req.minimum_inference_tier)
    if not decision.eligible:
        receipt = Receipt(egress=False, anonymization="refused", entities_redacted=0,
                          refusal_reason=decision.reason)
        return JSONResponse(status_code=409, headers=receipt.headers(),
                            content={"detail": "egress refused", "reason": decision.reason})

    choice = select_adapter(req.provider, resolved_tag, scope)
    if choice is None:
        receipt = Receipt(egress=False, anonymization="refused", entities_redacted=0,
                          refusal_reason="provider_unavailable")
        return JSONResponse(status_code=409, headers=receipt.headers(),
                            content={"detail": "egress refused", "reason": "provider_unavailable"})

    result = scrub(req.prompt, req.known_entities)
    if not verify_clean(result.masked_text, set(result.reverse_map), req.known_entities):
        receipt = Receipt(egress=False, anonymization="refused", entities_redacted=0,
                          refusal_reason="residual_after_scrub")
        return JSONResponse(status_code=409, headers=receipt.headers(),
                            content={"detail": "egress refused", "reason": "residual_after_scrub"})

    receipt = Receipt(egress=True, anonymization="applied",
                      entities_redacted=sum(result.entity_counts.values()),
                      entities_by_type=result.entity_counts, verified=True)
    headers = {**receipt.headers(), "X-TN-Tier": str(choice.tier), "X-TN-Provider": choice.provider}
    return StreamingResponse(
        _envelope_cloud(choice.adapter, result.masked_text, resolved_tag, scope, result.reverse_map),
        media_type="application/x-ndjson", headers=headers,
    )


async def _envelope_local(prompt: str, resolved_tag: str):
    """Local path: no scrub, no rehydration -> masked_prompt/raw_response are null."""
    yield json.dumps({"type": "meta", "masked_prompt": None}) + "\n"
    async for chunk in stream_generate(prompt, resolved_tag):
        yield json.dumps({"type": "chunk", "text": chunk}) + "\n"
    yield json.dumps({"type": "meta", "raw_response": None, "substitutions": []}) + "\n"


async def _envelope_cloud(adapter, masked_text: str, resolved_tag: str, scope: str,
                          reverse_map: dict[str, str]):
    """Cloud path: emit the masked prompt that leaves the device, stream the rehydrated
    response, then emit the model's raw (pre-rehydration) output + the substitutions applied.
    The raw text is accumulated by tee-ing the adapter stream BEFORE rehydration."""
    yield json.dumps({"type": "meta", "masked_prompt": masked_text}) + "\n"
    raw_chunks: list[str] = []

    async def _tee():
        async for c in adapter.stream(masked_text, resolved_tag, scope):
            raw_chunks.append(c)
            yield c

    async for out in rehydrate_async(_tee(), reverse_map):
        yield json.dumps({"type": "chunk", "text": out}) + "\n"
    raw = "".join(raw_chunks)
    subs = [{"placeholder": ph, "replacement": orig}
            for ph, orig in reverse_map.items() if ph in raw]
    yield json.dumps({"type": "meta", "raw_response": raw, "substitutions": subs}) + "\n"
