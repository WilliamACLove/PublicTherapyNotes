# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""PHI-at-rest column encryption for the api's Postgres (§D).

Transparent, application-level column encryption: SQLAlchemy TypeDecorators that
encrypt on write and decrypt on read, keyed by a deployment master key
(API_ENCRYPTION_KEY). Reuses the M1.1c.2 mechanism (Fernet) in the api's trust
domain. OPT-IN: with no key configured every decorator is a passthrough and columns
store plaintext -- byte-identical to pre-slice behavior. With a key set, PHI is
ciphertext at rest.

FAIL LOUD, never fail-open (the deliberate divergence from the gateway's fail-soft
credential store): a MALFORMED key refuses startup (never silently writes plaintext
PHI); a DECRYPT FAILURE on read raises (never returns plaintext, None, or a wrong
value for a clinical note). No key value, plaintext, or PHI is logged here."""

import base64
import json
from datetime import date

from cryptography.fernet import Fernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import settings


def _init_fernet(key: str | None) -> Fernet | None:
    """The api's cipher, or None when no key is configured (opt-in plaintext). A key
    that is set but MALFORMED raises here (uncaught) so the api refuses to start --
    a broken key must never silently downgrade to writing plaintext PHI."""
    if not key:
        return None
    return Fernet(key)


# Process-wide cipher, chosen once at import (safe-by-default: None => plaintext).
# Tests that toggle mode monkeypatch this module attribute directly.
_fernet: Fernet | None = _init_fernet(settings.api_encryption_key)


def phi_encryption_enabled() -> bool:
    """True when PHI columns are encrypted at rest (a deployment master key is
    configured). Read live from the module `_fernet`, so a test monkeypatch is
    reflected. Exposes only the boolean fact -- never the key or any PHI."""
    return _fernet is not None


class _EncryptedType(TypeDecorator):
    """Text-backed, key-conditional Fernet layer over a codec. Subclasses define
    `_encode` (value -> str) and `_decode` (str -> value). Reads `_fernet` live from
    the module namespace, so a monkeypatch in tests takes effect."""

    impl = Text
    cache_ok = True

    def _encode(self, value):  # value -> str
        raise NotImplementedError

    def _decode(self, value):  # str -> value
        raise NotImplementedError

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        payload = self._encode(value)
        if _fernet is None:
            return payload  # opt-in: no key -> plaintext (today's behavior)
        return _fernet.encrypt(payload.encode()).decode()

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if _fernet is None:
            return self._decode(value)  # no key -> value is plaintext
        # Key set: decrypt-or-RAISE. Never return plaintext/None/wrong value (fail-loud).
        plaintext = _fernet.decrypt(value.encode()).decode()
        return self._decode(plaintext)


class EncryptedString(_EncryptedType):
    """Encrypted str <-> str."""

    def _encode(self, value: str) -> str:
        return value

    def _decode(self, value: str) -> str:
        return value


class EncryptedJSON(_EncryptedType):
    """Encrypted dict/list <-> JSON text. Replaces a JSONB column (always read whole
    in Python; never queried with ->> in SQL, so opacity costs nothing)."""

    def _encode(self, value) -> str:
        return json.dumps(value)

    def _decode(self, value: str):
        return json.loads(value)


class EncryptedDate(_EncryptedType):
    """Encrypted datetime.date <-> ISO-8601 text."""

    def _encode(self, value: date) -> str:
        return value.isoformat()

    def _decode(self, value: str) -> date:
        return date.fromisoformat(value)


class EncryptedBytes(_EncryptedType):
    """Encrypted bytes <-> base64 text (M2b-1 recording-chunk audio). Text-backed like every
    encrypted column; base64 keeps the codec printable in the no-key (plaintext) mode."""

    def _encode(self, value: bytes) -> str:
        return base64.b64encode(value).decode()

    def _decode(self, value: str) -> bytes:
        return base64.b64decode(value)
