# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""The slice-D release gate (the analog of A's auth-coverage guard, B's data-isolation
guard, C's key-isolation gate): the PROD compose must expose exactly one front door.
Only `caddy` may publish host ports; every backend is internal-only; the app closes its
docs routes and sets the hardened env. A stray `ports:` on a backend fails CI."""

import pathlib

import yaml

REPO = pathlib.Path(__file__).resolve().parents[3]
PROD = REPO / "docker-compose.prod.yml"

BACKENDS = ["postgres", "gateway", "api", "web", "transcription"]


def _compose() -> dict:
    return yaml.safe_load(PROD.read_text())


def test_prod_compose_exists():
    assert PROD.exists(), "docker-compose.prod.yml must exist for LAN deployment"


def test_all_expected_services_present():
    services = _compose()["services"]
    for name in [*BACKENDS, "caddy"]:
        assert name in services, f"{name} missing from docker-compose.prod.yml"


def test_only_caddy_publishes_host_ports():
    services = _compose()["services"]
    assert "caddy" in services, "the TLS front door must be present"
    for name in BACKENDS:
        svc = services.get(name, {})
        assert not svc.get("ports"), f"{name} must NOT publish host ports (internal-only)"


def test_caddy_publishes_only_80_and_443():
    caddy = _compose()["services"]["caddy"]
    published = set()
    for p in caddy.get("ports", []):
        # short syntax "0.0.0.0:443:443" -> container port is the last field
        published.add(str(p).rsplit(":", 1)[-1])
    assert published == {"80", "443"}, f"caddy should publish only 80/443, got {published}"


def test_prod_sets_hardened_env():
    services = _compose()["services"]
    api_env = services["api"].get("environment", {})
    web_env = services["web"].get("environment", {})

    def _val(env, key):
        if isinstance(env, dict):
            return str(env.get(key, ""))
        # list form "KEY=VALUE"
        for item in env:
            if str(item).startswith(f"{key}="):
                return str(item).split("=", 1)[1]
        return ""

    assert _val(api_env, "SESSION_COOKIE_SECURE").lower() == "true"
    assert _val(web_env, "ORIGIN").startswith("https://")


def test_no_service_uses_host_networking():
    services = _compose()["services"]
    for name, svc in services.items():
        assert svc.get("network_mode") != "host", f"{name} must not use host networking"


def test_docs_routes_closed_in_app():
    # Belt-and-suspenders with the internal-only api: the app itself serves no schema.
    from app.main import app
    assert app.openapi_url is None and app.docs_url is None and app.redoc_url is None
