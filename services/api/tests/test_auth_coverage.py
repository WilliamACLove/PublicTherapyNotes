# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import uuid

from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from app.main import app

# The ONLY endpoints that may be reached without a session.
OPEN = {("GET", "/health"), ("POST", "/v1/auth/login")}


def _concrete(path: str) -> str:
    # Replace path params with a syntactically valid value so a 422 can't mask the 401.
    out = path
    while "{" in out:
        pre, _, rest = out.partition("{")
        _, _, post = rest.partition("}")
        out = pre + str(uuid.uuid4()) + post
    return out


def test_every_non_open_route_401s_without_a_session(migrated_db):
    c = TestClient(app)
    checked = 0
    # This FastAPI version (0.139) defers `include_router` into lazy `_IncludedRouter`
    # wrappers, so `app.routes` no longer holds flattened APIRoute objects directly
    # (that's the same indirection FastAPI's own OpenAPI generator resolves via
    # `iter_route_contexts` in fastapi/openapi/utils.py). We resolve through it too so
    # the guard actually walks every effective route instead of silently checking none.
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(ctx.original_route, APIRoute):
            continue
        for method in ctx.methods - {"HEAD", "OPTIONS"}:
            if (method, ctx.path) in OPEN:
                continue
            r = c.request(method, _concrete(ctx.path))
            assert r.status_code == 401, f"{method} {ctx.path} was not guarded (got {r.status_code})"
            checked += 1
    assert checked > 0  # sanity: we actually exercised guarded routes
