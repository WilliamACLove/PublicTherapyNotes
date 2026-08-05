# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""BYOK credential store + resolver (M1.1c, first pass; M1.1c.2 adds encrypted persistence;
Multi-user LAN sub-project C adds per-user scoping).

Clinician-entered provider API keys live in RAM for the gateway's process lifetime. With no
master key configured, they are NEVER written to disk/DB/logs (in-memory, safe default). With
`GATEWAY_ENCRYPTION_KEY` set, they persist ENCRYPTED at rest across restarts -- only ciphertext
ever touches disk. Keys are now scoped by `(scope, provider)`: each user's BYOK key is invisible
to every other scope. `resolve_key`/`key_source` are the single read paths every key-consumer
uses -- this scope's store value, else the GLOBAL `.env` deployment fallback (scope-independent
by design), else none/None. Every read path threads an explicit scope (a trailing default of
`""` keeps not-yet-migrated callers working, fail-safe: an empty/unknown scope never resolves
another user's key). `CredentialStore` is the sole storage seam. No function here returns a key
toward the caller-facing API layer."""

import contextlib
import json
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Protocol

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

logger = logging.getLogger(__name__)

# Serializes the read-modify-write in every store's set/clear so two concurrent writers
# (multi-user LAN) can't lose an update (slice D; closes the C-residual race).
_write_lock = threading.Lock()


class CredentialStore(Protocol):
    def get(self, scope: str, provider: str) -> str | None: ...
    def set(self, scope: str, provider: str, key: str) -> None: ...
    def clear(self, scope: str, provider: str) -> None: ...


class InMemoryCredentialStore:
    """RAM-only, keyed by (scope, provider): scope -> {provider: key}."""

    def __init__(self) -> None:
        self._keys: dict[str, dict[str, str]] = {}

    def get(self, scope: str, provider: str) -> str | None:
        return self._keys.get(scope, {}).get(provider)

    def set(self, scope: str, provider: str, key: str) -> None:
        with _write_lock:
            self._keys.setdefault(scope, {})[provider] = key

    def clear(self, scope: str, provider: str) -> None:
        with _write_lock:
            bucket = self._keys.get(scope)
            if bucket is not None:
                bucket.pop(provider, None)
                if not bucket:
                    self._keys.pop(scope, None)


class EncryptedFileCredentialStore:
    """Fernet-encrypted, file-backed (M1.1c.2; scoped by (scope, provider) as of Multi-user LAN
    sub-project C). Keys are decrypted into memory at startup; every mutation write-throughs a
    single encrypted token of the whole {scope: {provider: key}} map. Only ciphertext touches
    disk; no key value is ever logged. Fail-soft: a missing file starts empty; a
    corrupt/undecryptable file (tampered, or the master key was rotated) logs the exception TYPE
    only, starts empty, and continues -- never crash, never read stale plaintext (resolve_key
    still falls back to the .env deployment key). A legacy pre-multi-user flat {provider: key}
    file is detected by shape (its values are strings, not dicts), logged, and discarded --
    never misread as scope data."""

    def __init__(self, path: str, master_key: str) -> None:
        self._path = Path(path)
        self._fernet = Fernet(master_key)   # raises ValueError on a malformed key (caught in _make_store)
        self._keys: dict[str, dict[str, str]] = self._load()

    def _load(self) -> dict[str, dict[str, str]]:
        try:
            token = self._path.read_bytes()
        except OSError:
            # Covers the missing-file case (FileNotFoundError is an OSError subclass) AND any
            # other unreadable-path failure (PermissionError, IsADirectoryError, ownership drift
            # after a volume restore, etc.) -- all fail soft to an empty store, never crash.
            return {}
        try:
            data = json.loads(self._fernet.decrypt(token))
        except (InvalidToken, ValueError) as exc:
            logger.error("credential store unreadable, starting empty: %s", type(exc).__name__)
            return {}
        # New format is nested {scope: {provider: key}}. A legacy flat {provider: key}
        # file (M1.1c.2, pre-multi-user) has string values -> discard, start empty
        # (keys are re-entered). Never misread flat data as scope buckets.
        if isinstance(data, dict) and all(isinstance(v, dict) for v in data.values()):
            return {s: dict(p) for s, p in data.items()}
        logger.error("credential store not in scoped format (shape=%s), starting empty",
                     "flat" if isinstance(data, dict) else type(data).__name__)
        return {}

    def _write(self, new_map: dict[str, dict[str, str]]) -> None:
        """Encrypt + atomically write `new_map`; only on success does it become the in-memory
        map. Persist-before-commit: if the write fails (read-only volume, disk full), RAM and
        disk stay consistent -- neither is mutated -- and the exception propagates honestly."""
        token = self._fernet.encrypt(json.dumps(new_map).encode())
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write: temp file in the same dir + os.replace, so a crash can't corrupt the store.
        fd, tmp = tempfile.mkstemp(dir=str(self._path.parent), prefix=".cred", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(token)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self._path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        self._keys = new_map

    def get(self, scope: str, provider: str) -> str | None:
        return self._keys.get(scope, {}).get(provider)

    def set(self, scope: str, provider: str, key: str) -> None:
        with _write_lock:
            new_map = {s: dict(p) for s, p in self._keys.items()}
            new_map.setdefault(scope, {})[provider] = key
            self._write(new_map)

    def clear(self, scope: str, provider: str) -> None:
        with _write_lock:
            if self._keys.get(scope, {}).get(provider) is None:
                return
            new_map = {s: dict(p) for s, p in self._keys.items()}
            new_map[scope].pop(provider, None)
            if not new_map[scope]:
                new_map.pop(scope, None)
            self._write(new_map)


def _make_store() -> CredentialStore:
    """Select the credential store. Encrypted-file persistence iff a master key is configured;
    else RAM-only (session-only) -- safe-by-default. A malformed master key fails soft to
    in-memory so a bad GATEWAY_ENCRYPTION_KEY never crashes the gateway at startup."""
    if settings.gateway_encryption_key:
        try:
            return EncryptedFileCredentialStore(settings.credential_store_path, settings.gateway_encryption_key)
        except (ValueError, TypeError, OSError) as exc:
            logger.error("encrypted credential store unavailable (%s); using in-memory", type(exc).__name__)
            return InMemoryCredentialStore()
    return InMemoryCredentialStore()


# The process's credential store singleton (chosen at import; safe-by-default when no key).
store: CredentialStore = _make_store()

# provider id -> the settings attribute holding its .env deployment fallback.
_ENV_FALLBACK_ATTR: dict[str, str] = {
    "ollama_cloud": "ollama_cloud_api_key",
    "anthropic": "anthropic_api_key",
}


def _env_fallback(provider: str) -> str | None:
    """Read the .env fallback LIVE (getattr) so a monkeypatched value is honored."""
    attr = _ENV_FALLBACK_ATTR.get(provider)
    return getattr(settings, attr, None) if attr else None


def resolve_key(provider: str, scope: str = "") -> str | None:
    """The single read path: this scope's BYOK key, else the global .env deployment
    fallback, else None. An empty scope has no BYOK entries -> falls through to .env."""
    return store.get(scope, provider) or _env_fallback(provider)


def key_source(provider: str, scope: str = "") -> str:
    """Honest per-(provider, scope) signal for the UI -- NO key value. 'byok' if THIS
    user entered a key, else 'deployment' if a global .env fallback is set, else 'none'."""
    if store.get(scope, provider):
        return "byok"
    if _env_fallback(provider):
        return "deployment"
    return "none"


def credential_persistence_enabled() -> bool:
    """True when clinician-entered keys persist across restarts (a master key is configured).
    A capability flag for the UI -- NO secret."""
    return bool(settings.gateway_encryption_key)
