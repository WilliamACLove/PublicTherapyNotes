# Developer onboarding

This is the guide for going from `git clone` to a running, tested TherapyNotes stack. It only
documents commands that actually exist and have been exercised in this repo (see
`docs/HONEST-STATE.md` for what "exercised" means and what hasn't been yet).

## Prerequisites

- **Docker Desktop** (or equivalent Docker Engine + Compose v2) — runs Postgres, the gateway, the
  api, the transcription placeholder, and the web app.
- **Python 3.12** — the two backend services (`services/gateway`, `services/api`) target
  `requires-python = ">=3.12"`.
- **Node 22** — `web/` (SvelteKit).
- **Ollama, installed on the host** (not in a container, by default — see below) — install from
  [ollama.com](https://ollama.com), then pull the model this project targets:

  ```bash
  ollama pull gemma4:12b-mlx
  ```

  This is the default, recommended path (ADR-0003): the `gateway` container reaches host-managed
  Ollama at `http://host.docker.internal:11434`, which gets native GPU/Metal acceleration on
  macOS. See "Local inference" below for the containerized alternative.

  If your machine is memory-constrained (e.g. 16GB unified memory with other apps open), fall
  back to the smaller **Gemma 4 E4B** tag instead and set `OLLAMA_MODEL` accordingly in `.env` —
  see `docs/HONEST-STATE.md`'s "Model quality gate" note for the tradeoff.

## Clone and set up

```bash
git clone <this-repo-url>
cd TherapyNotes
make setup
```

`make setup` installs both Python services in editable mode with dev extras:

```bash
cd services/gateway && pip install -e ".[dev]"
cd services/api && pip install -e ".[dev]"
```

(Run this inside a virtualenv — e.g. `python3.12 -m venv .venv && source .venv/bin/activate` —
before `make setup` if you don't already have one active.)

For `web/`, install Node dependencies separately:

```bash
cd web && npm install
```

## Running the stack

```bash
make up      # docker compose up --build -d
make smoke   # curl the gateway and api /health endpoints
make down    # docker compose down -v
```

This brings up: `postgres` (pgvector-enabled), `gateway`, `api` (runs Alembic migrations on
container start via `entrypoint.sh`), `transcription` (health-only placeholder until M2), and
`web`.

The app requires a sign-in (there is no open registration — you provision accounts). Create one
and open the app the same way the [README](../README.md) describes:

```bash
docker compose exec api python -m app.manage create-user --username you   # prompts for a password
```

then visit **http://localhost:3000** and sign in. `/about` is readable before login; every other
route redirects to `/login` until you have a session.

### Local inference: host Ollama vs. containerized Ollama

- **Host-managed Ollama (default, recommended — ADR-0003):** install Ollama on the host as above
  and run `ollama pull gemma4:12b-mlx` once. `docker-compose.yml` points the `gateway` container at
  `http://host.docker.internal:11434` by default (`extra_hosts: ["host.docker.internal:host-gateway"]`
  makes that resolve from inside the container) — no extra compose profile needed.
- **Containerized Ollama (fallback, e.g. Linux hosts without a native install):**

  ```bash
  docker compose --profile local-ollama up
  docker compose exec ollama ollama pull gemma4:12b-mlx
  ```

  and set `OLLAMA_BASE_URL=http://ollama:11434` in `.env` (copy `.env.example`) so the gateway
  talks to the containerized instance instead of the host.

Local (Tier 1) inference is the default and needs no keys. Cloud inference is also implemented:
**Tier 3 (Ollama Cloud)** and **Tier 4 (Anthropic / Claude)** are served through the gateway's
privacy (anonymization) firewall — key-gated and fail-closed, so a cloud tier is only *available*
once a key is present (per-user via the app's Settings, or a global fallback in `.env`), and a
request for an unimplemented tier/provider (e.g. `openai`) still refuses honestly with `501` /
`provider_unavailable` rather than silently falling back. See `docs/HONEST-STATE.md` and
ADR-0006.

## Running tests

### Python (gateway + api)

```bash
cd services/gateway && python -m pytest
cd services/api && python -m pytest
```

or, from the repo root: `make lint && make test`.

The **api** test suite includes real-Postgres integration tests (Alembic migrations run against a
live database, not mocked) and the boundary test that enforces ADR-0002. Both need a reachable
Postgres. If you don't already have the compose stack's `postgres` running, start a standalone one
for testing:

```bash
docker run -d --name tn-testpg -p 5432:5432 \
  -e POSTGRES_USER=therapynotes -e POSTGRES_PASSWORD=therapynotes \
  -e POSTGRES_DB=therapynotes_test \
  pgvector/pgvector:pg16
```

The api tests default `TEST_DATABASE_URL` to
`postgresql+psycopg://therapynotes:therapynotes@localhost:5432/therapynotes_test`
(`services/api/tests/conftest.py`); override the env var if your test Postgres differs. Tear the
container down with `docker rm -f tn-testpg` when finished.

**The boundary test matters more than it looks like it does.** `services/api/tests/test_boundary.py`
asserts the entire `services/api/app` source tree contains no provider SDK, model-endpoint
string, or Ollama reference, and that `Settings` exposes only `gateway_base_url` — never a model
endpoint or key. This is what makes ADR-0002 ("the gateway is the sole egress point") an enforced
property of the codebase rather than a claim in a document. If you're adding code to `services/api`
and this test fails, that's very likely a sign the boundary was actually crossed, not a false
positive to work around.

### Web (the vitest gate)

```bash
cd web
npm run check       # svelte-check (types)
npm run build       # SvelteKit build (adapter-node)
npm run test:unit -- --run   # vitest (component *.svelte.test.ts in jsdom + pure *.test.ts in node)
```

These three are the web gate. **Vitest is the authoritative web check** — component tests use plain
DOM assertions (no `@testing-library/jest-dom`) with `requireAssertions: true`. The Playwright specs
under `web/tests/` are a **live-stack integration suite** (they drive a running stack, no `webServer`)
and are **not run in CI** — treat them as a manual check against a stack you've brought up and logged
into, not part of the gate.

## Architecture overview

- **`services/gateway`** (FastAPI) — the **only** service allowed to know a model provider's
  endpoint or hold a provider credential (ADR-0002). Exposes `GET /health`, `GET /v1/tiers`,
  `POST /v1/infer`, plus model-discovery and credential-store routes. It implements Tier 1 (local
  Ollama) always, and Tier 3 (Ollama Cloud) / Tier 4 (Anthropic) through the privacy
  **anonymization firewall** (`app/anonymization`, `app/providers/`), key-gated and fail-closed; an
  unimplemented tier/provider returns `501` / `provider_unavailable` rather than a silent fallback.
- **`services/api`** (FastAPI) — the clinical service: authentication + server-side sessions
  (`/v1/auth`), per-user-scoped client CRUD, the core data model (10 tables + pgvector,
  Alembic-managed — see `app/models.py`), and the activity/note lifecycle under `/v1/activities`
  (generate, sign, amend, safety acknowledgement, model audit), all proxying inference to the
  gateway. It never imports a provider SDK and never references a model endpoint directly —
  enforced by the boundary test above.
- **`services/transcription`** — placeholder (`GET /health` only) until M2; no STT/diarization
  yet.
- **`web`** (SvelteKit) — the browser SPA. Talks to `api`, never directly to `gateway` or a
  provider.
- **Postgres (pgvector)** — the one shared datastore, reached only from `api`.

**The gateway-as-sole-egress boundary** is the single most important architectural property in
this codebase: everything else (future anonymization, tier enforcement, cloud-egress audit
logging) only matters if this boundary holds. See
ADR-0002.

**The local-only default, and the firewall when you leave it**: by default every component that
runs (`gateway` → host/containerized Ollama) stays on the local machine and no PHI leaves the
device. If you opt into a cloud tier (3/4) by adding a key, the note is de-identified through the
privacy (anonymization) firewall *before* anything egresses, and only the de-identified payload
leaves — with an in-app receipt of exactly what was sent. Unsupported tiers/providers still refuse
with `501`. See `docs/HONEST-STATE.md` for exactly what's real vs. scaffolded, and
ADR-0006 for the design
contract that governs cloud egress.

Other ADRs worth reading before contributing:

- ADR-0001 — why SvelteKit, not React (the future
  desktop launcher constrains today's frontend choice).
- ADR-0003 — host-managed vs. containerized Ollama.
- ADR-0004 — the dual license (this doc's sibling).
- ADR-0005 — the four-state trust pill and
  ground-truth fidelity bar (design contract, not yet built).
- `docs/HONEST-STATE.md` — the single source of truth for what's real vs.
  scaffolded in this milestone. Read this before assuming anything works.

## Adding an Alembic migration

Migrations live in `services/api/app/migrations/versions/`; `app/migrations/env.py` binds to
`app.db.Base.metadata` (all tables registered via `app.models`) and to `settings.database_url`.
To add one:

```bash
cd services/api
source ../../.venv/bin/activate   # or however you activate your venv
alembic revision --autogenerate -m "describe the change"
```

Review the generated file in `app/migrations/versions/` before committing — autogenerate is a
starting point, not a guarantee (check column types, server defaults, and index/constraint names
against what you intended, the way `0001_initial.py` does for the initial 6 tables +
`vector` extension). Migrations run automatically on container start
(`services/api/entrypoint.sh`) and are exercised for real (not mocked) by
`services/api/tests/test_migrations.py` against a live Postgres.

## How CI works

`.github/workflows/ci.yml` has two jobs:

- **`python`** — spins up a real Postgres service container, then runs `ruff check services`,
  `services/gateway`'s pytest suite, and `services/api`'s pytest suite (including the real-Postgres
  integration tests and the boundary test) against it, followed by the two **release-blocking P0
  gates**: P0-1 (`tests/fabrication_adversarial/`) and P0-2 (`tests/safety_recall/`). A regression
  in either fails CI.
- **`compose-smoke`** — builds and brings up `postgres`, `gateway`, `api`, `transcription`, and
  `web`, polls `/health` on the gateway and api and `GET /` on the web, asserts that an egress
  request the firewall refuses returns the honest fail-closed `409` (not a silent success), and
  exercises **the browser round-trip** (`localhost:3000/api/clients` → web hook → api
  `/v1/clients`), which — since `/v1/clients` is auth-guarded — returns `401` unauthenticated,
  proving the full browser→web→api path reached a migrated, running api. It deliberately does
  **not** pull a model or exercise real inference, so CI never depends on Ollama actually being
  loaded with a model (see ADR-0003's Consequences section for why).

CI does not run the web unit suite (vitest) or the Playwright integration specs — vitest is run as
the local web gate (see the "Web" section above), and the Playwright specs need a running,
logged-in stack. See `docs/HONEST-STATE.md` for the known gap and why.

## Two front doors

There are two ways to run this stack, for two different audiences:

- **Clinicians** will get a signed, one-click desktop launcher (Electron, reusing the Donna /
  LQ.AI launcher playbook) that stands the stack up from pre-built images — no terminal, no
  Docker knowledge required. **Not yet built in M0** (see `docs/HONEST-STATE.md`).
- **Developers / tinkerers** use `docker compose up` directly against this repo, per "Running the
  stack" above.

Both front doors are meant to bring up the same stack; the launcher is just a friendlier door to
it, and ADR-0001/ADR-0003 are written to anticipate what it will need.
