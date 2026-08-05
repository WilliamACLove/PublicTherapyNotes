# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://therapynotes:therapynotes@localhost:5432/therapynotes"
    gateway_base_url: str = "http://localhost:8100"
    transcription_base_url: str = "http://localhost:8200"
    # Label only (for provenance display) — NOT a model endpoint or provider hostname.
    default_model: str = "gemma4:12b-mlx"
    # Stage-3 grounding judge: ON by default (M1d.2 D2). Fallback-only — it fires only
    # on spans that fail exact+tolerant, one local call each, so exact-match notes pay
    # nothing; it turns a faithful paraphrase into yellow instead of a false red. It
    # NEVER manufactures a green: a judge error/unparseable verdict yields `unverified`.
    verification_judge_enabled: bool = True
    # Safety-critical detection model pass (P0-2). ON by default: recall is the P0 — the
    # model only ADDS grounded detections (over-surfacing is acceptable, FR-SAFE-5), so
    # unlike the verification judge there is no false-green risk to being on. The
    # deterministic lexicon is the always-on floor regardless of this flag.
    safety_model_enabled: bool = True
    # PHI-at-rest column encryption (§D). A Fernet.generate_key() value; unset => opt-in
    # plaintext (byte-identical to pre-slice). Set => PHI columns are ciphertext at rest.
    # A malformed value refuses startup (fail-loud); see app/crypto.py.
    api_encryption_key: str | None = None
    # Multi-user auth (sub-project A). Server-side sessions; opaque cookie.
    session_cookie_name: str = "tn_session"
    session_cookie_secure: bool = False       # True in the TLS/LAN deploy (slice D); off for loopback dev
    session_cookie_samesite: str = "strict"
    session_ttl_hours: int = 12               # absolute session lifetime
    # Slice D login rate-limiting. A username+IP with >= login_max_fails failures within
    # login_window_seconds is locked out for login_lockout_seconds (429). Reset on success.
    # In-memory (single api process); the source IP is Caddy's X-Forwarded-For (the sole
    # reachable front door). Does NOT change the constant-time enumeration property.
    login_max_fails: int = 5
    login_window_seconds: int = 900
    login_lockout_seconds: int = 900
    # Slice D: how often the background reaper purges expired auth_session rows.
    # Housekeeping only -- current_user already enforces TTL at read time.
    session_reap_interval_seconds: int = 3600


settings = Settings()
