# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    COOKIE_NAME,
    clear_session_cookie,
    create_session,
    current_user,
    hash_password,
    revoke_session,
    set_session_cookie,
    verify_password,
)
from app.db import get_session
from app.login_throttle import client_ip, throttle
from app.models import User
from app.schemas import LoginIn

router = APIRouter(prefix="/v1/auth", tags=["auth"])

# Computed once at import so login always pays one argon2 verify, even for unknown
# usernames — otherwise response latency would leak which usernames exist.
_DUMMY_HASH = hash_password("constant-time-placeholder")


def _user_out(user: User) -> dict:
    return {"id": str(user.id), "username": user.username, "display_name": user.display_name}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response,
          db: Session = Depends(get_session)) -> dict:
    ip = client_ip(request)
    if throttle.is_locked(body.username, ip):
        # Locked out: refuse before doing work. Generic message (no enumeration); the
        # 429 concerns THIS (username, ip) which the caller themselves tripped.
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="too many login attempts; try again later")
    user = db.scalar(select(User).where(User.username == body.username))
    # Constant-time: always run one argon2 verify (real hash for an active user,
    # else a dummy) so response latency doesn't reveal whether a username exists.
    reference = user.password_hash if (user is not None and user.is_active) else _DUMMY_HASH
    ok = verify_password(body.password, reference)
    if user is None or not user.is_active or not ok:
        throttle.record_failure(body.username, ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid username or password")
    throttle.record_success(body.username, ip)
    token = create_session(db, user)
    set_session_cookie(response, token)
    return _user_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(current_user)])
def logout(request: Request, response: Response, db: Session = Depends(get_session)) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        revoke_session(db, token)
    clear_session_cookie(response)


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return _user_out(user)
