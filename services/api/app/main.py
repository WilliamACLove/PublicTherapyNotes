# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from fastapi import Depends, FastAPI

from app.activities import router as activities_router
from app.auth import current_user
from app.auth_router import router as auth_router
from app.clients import router as clients_router
from app.consent import router as consent_router
from app.credentials_proxy import router as credentials_router
from app.mindmap_routes import router as mindmap_router
from app.models_proxy import router as models_router
from app.recordings import router as recordings_router
from app.retention_routes import router as retention_router
from app.safety_feedback import router as safety_feedback_router
from app.session_reaper import lifespan
from app.status import router as status_router
from app.transcription_proxy import router as transcription_router

# Docs/schema routes are closed (slice D): the api is internal-only behind the web proxy,
# and a networked deployment must not publish an unauthenticated schema surface.
app = FastAPI(title="TherapyNotes API", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "api"}


_authed = [Depends(current_user)]
app.include_router(clients_router, dependencies=_authed)
app.include_router(activities_router, dependencies=_authed)
app.include_router(mindmap_router, dependencies=_authed)
app.include_router(models_router, dependencies=_authed)
app.include_router(safety_feedback_router, dependencies=_authed)
app.include_router(credentials_router, dependencies=_authed)
app.include_router(status_router, dependencies=_authed)
app.include_router(transcription_router, dependencies=_authed)
app.include_router(consent_router, dependencies=_authed)
app.include_router(recordings_router, dependencies=_authed)
app.include_router(retention_router, dependencies=_authed)
app.include_router(auth_router)
