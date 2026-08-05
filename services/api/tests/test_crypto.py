# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

import datetime
import json

import pytest
from cryptography.fernet import Fernet, InvalidToken

from app import crypto
from app.crypto import EncryptedDate, EncryptedJSON, EncryptedString, _init_fernet


@pytest.fixture
def keyed(monkeypatch):
    """Activate a real cipher as the process-wide _fernet for the test."""
    monkeypatch.setattr(crypto, "_fernet", Fernet(Fernet.generate_key()))


@pytest.fixture
def keyless(monkeypatch):
    monkeypatch.setattr(crypto, "_fernet", None)


def test_string_round_trip_encrypts(keyed):
    t = EncryptedString()
    token = t.process_bind_param("Jordan Vance", None)
    assert token is not None and "Jordan Vance" not in token  # ciphertext, not plaintext
    assert t.process_result_value(token, None) == "Jordan Vance"


def test_json_round_trip(keyed):
    t = EncryptedJSON()
    payload = {"a": 1, "b": [2, 3]}
    token = t.process_bind_param(payload, None)
    assert token != json.dumps(payload)  # ciphertext, not the serialized plaintext
    assert t.process_result_value(token, None) == payload


def test_date_round_trip(keyed):
    t = EncryptedDate()
    d = datetime.date(1990, 5, 17)
    token = t.process_bind_param(d, None)
    assert "1990" not in token
    assert t.process_result_value(token, None) == d


def test_none_passes_through_both_directions(keyed):
    for t in (EncryptedString(), EncryptedJSON(), EncryptedDate()):
        assert t.process_bind_param(None, None) is None
        assert t.process_result_value(None, None) is None


def test_empty_string_round_trips(keyed):
    t = EncryptedString()
    token = t.process_bind_param("", None)
    assert t.process_result_value(token, None) == ""


def test_no_key_is_plaintext_passthrough(keyless):
    s, j, d = EncryptedString(), EncryptedJSON(), EncryptedDate()
    assert s.process_bind_param("hi", None) == "hi"
    assert s.process_result_value("hi", None) == "hi"
    assert j.process_bind_param({"x": 1}, None) == '{"x": 1}'
    assert j.process_result_value('{"x": 1}', None) == {"x": 1}
    assert d.process_bind_param(datetime.date(2020, 1, 2), None) == "2020-01-02"
    assert d.process_result_value("2020-01-02", None) == datetime.date(2020, 1, 2)


def test_decrypt_failure_raises_never_plaintext(monkeypatch):
    # A token from key A cannot be read under key B -> raise (fail-loud).
    a, b = Fernet(Fernet.generate_key()), Fernet(Fernet.generate_key())
    monkeypatch.setattr(crypto, "_fernet", a)
    token = EncryptedString().process_bind_param("secret", None)
    monkeypatch.setattr(crypto, "_fernet", b)
    with pytest.raises(InvalidToken):
        EncryptedString().process_result_value(token, None)


def test_plaintext_under_key_raises(keyed):
    # A plaintext value read while a key is active (a forgotten cutover) -> raise,
    # never silently return the plaintext.
    with pytest.raises(InvalidToken):
        EncryptedString().process_result_value("not-a-token", None)


def test_malformed_key_refuses_startup():
    with pytest.raises((ValueError, TypeError)):
        _init_fernet("this-is-not-a-fernet-key")


def test_no_key_init_returns_none():
    assert _init_fernet(None) is None
    assert _init_fernet("") is None


def test_encrypted_bytes_roundtrip_no_key(monkeypatch):
    """No key configured -> plaintext mode: bytes survive the codec as base64 text."""
    from app import crypto

    monkeypatch.setattr(crypto, "_fernet", None)
    t = crypto.EncryptedBytes()
    stored = t.process_bind_param(b"\x00\x01audio-bytes\xff", None)
    assert isinstance(stored, str)
    assert t.process_result_value(stored, None) == b"\x00\x01audio-bytes\xff"


def test_encrypted_bytes_roundtrip_with_key(monkeypatch):
    """Key configured -> ciphertext at rest; raw bytes never appear in the stored value."""
    from cryptography.fernet import Fernet

    from app import crypto

    monkeypatch.setattr(crypto, "_fernet", Fernet(Fernet.generate_key()))
    t = crypto.EncryptedBytes()
    stored = t.process_bind_param(b"RIFFfake-audio", None)
    assert b"RIFFfake-audio" not in stored.encode()
    import base64 as b64
    assert b64.b64encode(b"RIFFfake-audio").decode() not in stored
    assert t.process_result_value(stored, None) == b"RIFFfake-audio"


def test_encrypted_bytes_none_passthrough(monkeypatch):
    from app import crypto

    monkeypatch.setattr(crypto, "_fernet", None)
    t = crypto.EncryptedBytes()
    assert t.process_bind_param(None, None) is None
    assert t.process_result_value(None, None) is None
