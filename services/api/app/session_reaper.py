# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Expired-session reaper (multi-user LAN slice D).

Housekeeping: periodically delete auth_session rows past their expiry. `current_user`
already refuses an expired session at read time (fail-closed), so this only prevents
table bloat -- it is not an auth-enforcement path. Fail-soft: a reap error is logged
and the loop continues; it never crashes the api."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import AuthSession

logger = logging.getLogger(__name__)


def reap_expired_sessions(db: Session) -> int:
    """Delete every auth_session row with expires_at <= now(). Returns the row count."""
    result = db.execute(delete(AuthSession).where(AuthSession.expires_at <= datetime.now(UTC)))
    db.commit()
    return result.rowcount or 0


async def _reap_once() -> None:
    # Run the sync DB work off the event loop.
    def _work() -> int:
        with SessionLocal() as db:
            return reap_expired_sessions(db)
    try:
        n = await asyncio.to_thread(_work)
        if n:
            logger.info("session reaper purged %d expired session(s)", n)
    except Exception as exc:  # noqa: BLE001 -- fail-soft: never let housekeeping crash the api
        logger.error("session reaper failed: %s", type(exc).__name__)


async def _reaper_loop() -> None:
    while True:
        await _reap_once()
        await asyncio.sleep(settings.session_reap_interval_seconds)


@contextlib.asynccontextmanager
async def lifespan(app):
    # Reap once at startup, then on an interval for the process lifetime.
    task = asyncio.create_task(_reaper_loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
