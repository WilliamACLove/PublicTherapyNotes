# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""In-memory login rate-limiter (multi-user LAN slice D).

Tracks recent failed logins per (username, source-IP) and locks the pair out after
`max_fails` failures within `window_seconds`, for `lockout_seconds`. Cleared on a
successful login. In-memory because a single api process serves the whole home
deployment; a restart (far slower than the lockout window) resetting the counters is
acceptable for brute-force defense. This does NOT change the constant-time username-
enumeration property: the lock check gates a (username, ip) the attacker themselves
tripped -- it adds no known-vs-unknown-user signal (see auth_router.login)."""

import threading
import time
from collections import defaultdict
from collections.abc import Callable

from app.config import settings


class LoginThrottle:
    def __init__(self, *, max_fails: int, window_seconds: int, lockout_seconds: int,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._max_fails = max_fails
        self._window = window_seconds
        self._lockout = lockout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._fails: dict[tuple[str, str], list[float]] = defaultdict(list)
        self._locked_until: dict[tuple[str, str], float] = {}

    def is_locked(self, username: str, ip: str) -> bool:
        key = (username, ip)
        now = self._clock()
        with self._lock:
            until = self._locked_until.get(key)
            if until is not None:
                if now < until:
                    return True
                # Lock elapsed -> clear it and the stale failure list.
                self._locked_until.pop(key, None)
                self._fails.pop(key, None)
            return False

    def record_failure(self, username: str, ip: str) -> None:
        key = (username, ip)
        now = self._clock()
        with self._lock:
            recent = [t for t in self._fails[key] if now - t < self._window]
            recent.append(now)
            self._fails[key] = recent
            if len(recent) >= self._max_fails:
                self._locked_until[key] = now + self._lockout

    def record_success(self, username: str, ip: str) -> None:
        key = (username, ip)
        with self._lock:
            self._fails.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()
            self._locked_until.clear()


def client_ip(request) -> str:
    """The source IP for throttling: the RIGHT-most X-Forwarded-For entry, else the socket
    peer. Caddy (the sole TLS front door) APPENDS its observed client IP to the header, and
    `web` forwards it verbatim without adding its own -- so the right-most entry is Caddy's
    observed IP, which the client cannot spoof (a client-supplied left-most value is
    untrusted). This is safe ONLY because Caddy is the single XFF-writing hop and no backend
    is LAN-reachable (the exposure guard defends that). XFF feeds ONLY the rate-limit key --
    never an auth/scoping decision."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[-1].strip()
    return request.client.host if request.client else ""


throttle = LoginThrottle(
    max_fails=settings.login_max_fails,
    window_seconds=settings.login_window_seconds,
    lockout_seconds=settings.login_lockout_seconds,
)
