# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Password auth + server-side sessions (multi-user LAN sub-project A).

Login mints a random opaque token, stores only its SHA-256 hash in `auth_session`,
and returns the raw token in an HttpOnly cookie. `current_user` resolves the cookie
per request or raises 401 (fail-closed). No token/hash/password is ever logged.
`current_user` is the single enforcement point; per-user data scoping is slice B."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.models import AuthSession, User

_ph = PasswordHasher()
COOKIE_NAME = settings.session_cookie_name


def hash_password(plaintext: str) -> str:
    return _ph.hash(plaintext)


def verify_password(plaintext: str, encoded: str) -> bool:
    try:
        return _ph.verify(encoded, plaintext)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    """Mint an opaque token, persist only its hash, return the RAW token (for the cookie)."""
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    db.add(AuthSession(user_id=user.id, token_hash=_hash_token(token), expires_at=expires))
    db.commit()
    return token


def revoke_session(db: Session, token: str) -> None:
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if row is not None:
        db.delete(row)
        db.commit()


def current_user(request: Request, db: Session = Depends(get_session)) -> User:
    """The single enforcement point. Fail-closed: any failure -> 401."""
    unauth = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise unauth
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if row is None or row.expires_at <= datetime.now(UTC):
        raise unauth
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise unauth
    return user


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite=settings.session_cookie_samesite,
        secure=settings.session_cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/")
