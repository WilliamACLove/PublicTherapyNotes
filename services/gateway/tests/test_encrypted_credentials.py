# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import contextlib

from cryptography.fernet import Fernet

from app.config import settings
from app.credentials import (
    EncryptedFileCredentialStore,
    InMemoryCredentialStore,
    _make_store,
    credential_persistence_enabled,
)


def _key() -> str:
    return Fernet.generate_key().decode()


def test_roundtrip_persists_across_instances(tmp_path):
    p = str(tmp_path / "cred.enc")
    k = _key()
    EncryptedFileCredentialStore(p, k).set("user-a", "anthropic", "sk-byok")
    # A FRESH instance over the same file decrypts the same value -> survives "restart".
    assert EncryptedFileCredentialStore(p, k).get("user-a", "anthropic") == "sk-byok"


def test_clear_persists(tmp_path):
    p = str(tmp_path / "cred.enc")
    k = _key()
    s = EncryptedFileCredentialStore(p, k)
    s.set("user-a", "anthropic", "sk")
    s.clear("user-a", "anthropic")
    assert EncryptedFileCredentialStore(p, k).get("user-a", "anthropic") is None


def test_file_is_ciphertext_not_plaintext(tmp_path):
    p = tmp_path / "cred.enc"
    EncryptedFileCredentialStore(str(p), _key()).set("user-a", "anthropic", "sk-SECRET-123")
    raw = p.read_bytes()
    assert b"sk-SECRET-123" not in raw and b"anthropic" not in raw   # encrypted at rest


def test_missing_file_starts_empty(tmp_path):
    assert EncryptedFileCredentialStore(str(tmp_path / "nope.enc"), _key()).get("user-a", "anthropic") is None


def test_unreadable_path_is_fail_soft(tmp_path):
    # Path is a DIRECTORY, not a file -> read_bytes() raises IsADirectoryError, an OSError
    # subclass that is NOT FileNotFoundError. Before the fix, _load only caught
    # FileNotFoundError, so this would propagate out of __init__ and crash the gateway at
    # import. Realistic on a self-hosted LAN box: wrong-ownership bind mount, or the
    # credential file recreated as a directory after a volume restore.
    d = tmp_path / "isdir.enc"
    d.mkdir()
    s = EncryptedFileCredentialStore(str(d), _key())    # must NOT raise
    assert s.get("user-a", "anthropic") is None


def test_persist_failure_leaves_ram_and_disk_unchanged(tmp_path, monkeypatch):
    p = str(tmp_path / "cred.enc")
    k = _key()
    s = EncryptedFileCredentialStore(p, k)
    s.set("user-a", "anthropic", "sk-original")

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("app.credentials.os.replace", _boom)
    with contextlib.suppress(OSError):   # the raise is the point; this test asserts the AT-REST state after it
        s.set("user-a", "anthropic", "sk-new")
    # In-memory map must NOT have been mutated by the failed write (persist-before-commit).
    assert s.get("user-a", "anthropic") == "sk-original"
    # Disk must still hold the original value too -- RAM and disk stay consistent.
    assert EncryptedFileCredentialStore(p, k).get("user-a", "anthropic") == "sk-original"


def test_corrupt_file_is_fail_soft(tmp_path):
    p = tmp_path / "cred.enc"
    p.write_bytes(b"not a fernet token")
    s = EncryptedFileCredentialStore(str(p), _key())    # must NOT raise
    assert s.get("user-a", "anthropic") is None


def test_wrong_master_key_is_fail_soft(tmp_path):
    p = str(tmp_path / "cred.enc")
    EncryptedFileCredentialStore(p, _key()).set("user-a", "anthropic", "sk")
    assert EncryptedFileCredentialStore(p, _key()).get("user-a", "anthropic") is None   # different key


def test_make_store_selects_encrypted_when_key_set(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "gateway_encryption_key", _key())
    monkeypatch.setattr(settings, "credential_store_path", str(tmp_path / "cred.enc"))
    assert isinstance(_make_store(), EncryptedFileCredentialStore)


def test_make_store_in_memory_when_no_key(monkeypatch):
    monkeypatch.setattr(settings, "gateway_encryption_key", None)
    assert isinstance(_make_store(), InMemoryCredentialStore)


def test_make_store_malformed_key_falls_back_to_memory(monkeypatch, tmp_path):
    # A bad master key must NOT crash the gateway at import -> fall back to in-memory.
    monkeypatch.setattr(settings, "gateway_encryption_key", "not-a-valid-fernet-key")
    monkeypatch.setattr(settings, "credential_store_path", str(tmp_path / "cred.enc"))
    assert isinstance(_make_store(), InMemoryCredentialStore)


def test_credential_persistence_enabled(monkeypatch):
    monkeypatch.setattr(settings, "gateway_encryption_key", None)
    assert credential_persistence_enabled() is False
    monkeypatch.setattr(settings, "gateway_encryption_key", _key())
    assert credential_persistence_enabled() is True


def test_encrypted_store_is_scoped(tmp_path):
    p = str(tmp_path / "cred.enc")
    k = _key()
    s = EncryptedFileCredentialStore(p, k)
    s.set("user-a", "anthropic", "sk-a")
    s.set("user-b", "anthropic", "sk-b")
    # A fresh instance over the same file decrypts the whole nested map.
    fresh = EncryptedFileCredentialStore(p, k)
    assert fresh.get("user-a", "anthropic") == "sk-a"
    assert fresh.get("user-b", "anthropic") == "sk-b"
    assert fresh.get("user-c", "anthropic") is None


def test_on_disk_token_decrypts_to_nested_map(tmp_path):
    import json

    from cryptography.fernet import Fernet
    p = tmp_path / "cred.enc"
    k = _key()
    EncryptedFileCredentialStore(str(p), k).set("user-a", "anthropic", "sk-a")
    decrypted = json.loads(Fernet(k).decrypt(p.read_bytes()))
    assert decrypted == {"user-a": {"anthropic": "sk-a"}}   # nested, not flat


def test_legacy_flat_file_fails_soft_to_empty(tmp_path):
    # A pre-multi-user flat {provider: key} file must NOT crash and must NOT be read as
    # scope data; it is discarded (keys are re-entered post-format-change).
    import json

    from cryptography.fernet import Fernet
    p = tmp_path / "cred.enc"
    k = _key()
    p.write_bytes(Fernet(k).encrypt(json.dumps({"anthropic": "sk-legacy"}).encode()))
    s = EncryptedFileCredentialStore(str(p), k)             # must NOT raise
    assert s.get("user-a", "anthropic") is None
    assert s.get("", "anthropic") is None                   # not misread as a scope, either
