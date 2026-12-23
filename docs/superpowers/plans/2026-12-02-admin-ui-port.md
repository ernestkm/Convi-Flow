# Convi-Flow Admin UI port — implementation plan

**Developed By Ernest Manamela**

Owner decisions of 2026-12-01 (see the design-spec addendum and the upstream
gap analysis): full Admin UI port, staged by dependency, single Convi-Flow
identity. This plan turns that into ordered tasks. Every task keeps the
repository invariants: fail-closed defaults, loopback bindings, env-var-name
secrets, bounded waits, focused tests, and gated delivery.

## Task 1: Operator admin API in the Convi-Flow service

**Files:** `conviflow/admin.py` (new), `conviflow/app.py`, `conviflow/config.py`,
example config, `.env.example`, compose passthrough, tests, deployment docs.

- `service.admin_enabled: false` in the source example (fail-closed like
  `audio_fork_available`); enabling requires both
  `CONVIFLOW_ADMIN_USER`/`CONVIFLOW_ADMIN_PASSWORD` env names, and startup
  fails if the values are missing at runtime.
- Listener: stdlib `ThreadingHTTPServer` on `service.host:service.port`
  (loopback by default), Basic Auth with `hmac.compare_digest`.
- Endpoints (all authenticated, JSON):
  - `GET /admin/health` — liveness.
  - `GET /admin/status` — version, uptime, active calls from a new
    `CallRegistry`, bounded provider checks (VoiceStudio `/health`, ESL
    `api status`), redacted config.
  - `GET /admin/logs?lines=N` — last N lines from an in-process redacting ring
    buffer.
  - `GET /admin/config` — redacted config plus writability of the config path.
  - `POST /admin/config/validate` — validate YAML text with `load_settings`
    without applying.
  - `POST /admin/restart` — graceful stop then controlled process exit; the
    compose `restart: unless-stopped` policy re-launches the container with the
    new config. Config **writes stay external**: the runtime config mount is
    read-only by design, so the UI backend (Task 3) owns file writes.
- Bounded waits everywhere (2 s provider checks, 256 KB body cap, 1000-line
  log cap). No secret values in any response or log line.

## Task 2: UI foundation (frontend port scaffold)

- Port the upstream Vite/React shell into `admin_ui/frontend` with Convi-Flow
  identity only: branding, titles, theme tokens; strip inherited pages that
  have no Convi-Flow backend (providers/pipelines/agents/tools/vicidial/
  outbound/local-ai/wizard) until Tasks 4+ build those capabilities.
- Keep the upstream build tooling (Vite, TypeScript, Vitest) and its tests for
  the retained shell; add a CI job building the frontend and running its tests.
- The UI talks only to the Task 1 admin API shapes for now.

## Task 3: UI backend + login + dashboard

- `admin_ui/backend` FastAPI app (upstream pattern, rebranded) that:
  - serves the built frontend,
  - provides session login backed by the same admin credentials,
  - proxies/extends the admin API: status, logs, config read/validate,
    config file write (the UI container mounts the repository config
    read-write), then triggers the service restart endpoint,
  - binds loopback with the reviewed proxy path for any remote access.
- Dashboard: service card (version/uptime/config), live calls, provider
  health, streaming log viewer. Config editor: YAML edit + validate + apply +
  restart, with the existing config validation as the gate.

## Task 4: Security review + deployment staging

- Review auth, CORS, secret handling, container permissions, and the Docker
  socket question (the UI does not get Docker authority in v1; restart uses the
  service endpoint from Task 1).
- Live exposure (public hostname path or separate admin hostname) is a separate
  approved change: DNS/certificate/proxy review before anything is published.
  Default guidance: loopback or VPN/SSH-tunnel access only.

## Task 5+: Capability-linked pages

Call history page lands with engine call history (gap-analysis item 3);
Tools/Agents pages land with telephony tools (item 4); realtime-provider pages
land with provider adapters (item 5). Each capability ships engine-first,
UI-second, with tests at both layers.

## Gates per task

Focused tests (`tests/conviflow`), UI tests where applicable,
`scripts/validate_conviflow.py`, compileall, config and Compose checks with
synthetic values, `git diff --check`, independent review before merge.

## Delivery log

- **Task 1 (2026-12-02):** merged as `0b33414a` (PR #18) — authenticated
  operator admin API, fail-closed, 26 focused tests.
- **Task 2 (2026-12-02):** `admin_ui/frontend` scaffold committed: Vite/React 19/
  TypeScript shell with Convi-Flow identity, Basic-Auth login against
  `/admin/health`, dashboard (service card, active calls, provider health,
  10 s auto-refresh), theme toggle, skip link, four Vitest cases, and a CI
  `admin-ui` job (typecheck, test, production build). Inherited pages with no
  Convi-Flow backend are not ported. Assets are not served yet; Task 3 hosts
  them.
- **Task 3 (2026-12-02):** merged as `7b0540cc` (PR #20) — `convi_ui` FastAPI
  backend under `admin_ui/backend` serves the built frontend with signed
  cookie sessions against the admin credentials, proxies only allowlisted
  engine admin paths with credentials injected server-side, and applies
  configuration through the engine (validate → bounded atomic replace →
  controlled restart). Frontend moves to cookie sessions and gains config and
  logs pages. Optional `admin-ui` Compose profile service on loopback 3003
  (read-only root, `cap_drop: ALL`); repository config directory mounted
  read-write for atomic rename. 46 backend tests; full suite 132 + 14 subtests.
- **Task 4 (2026-12-02):** merged as `2097f12d` (PR #22) — security review
  recorded in `docs/CONVI_FLOW/ADMIN_UI_SECURITY.md` with two hardening fixes:
  a strict Content-Security-Policy (theme script externalized so the
  production bundle has no inline scripts) and local rejection of oversized
  config-apply payloads; verified with headless Chromium (zero CSP
  violations) and a live cookie sign-in round trip; 48 backend tests.
- **Task 5 (2026-12-23):** call history delivered engine-first and UI-second —
  `conviflow/admin.py` gains authenticated `GET /admin/calls` (bounded
  `limit`/`offset`, `agent` filter, newest first), `GET /admin/calls/summary`,
  and `GET /admin/calls/{uuid}` from the engine's `CallStore`, returning only
  lifecycle fields (stored metadata excluded) and failing closed with `503`
  when `operator.calls_db` is unset; `CallStore` serializes concurrent access
  with a lock and SQLite busy timeout. `convi_ui` allowlists those read-only
  paths behind its session and proxies them; the React console adds a Call
  History page with summary cards, agent filter, pagination, and the nav entry.
  Relationship decision: `admin_ui` (`convi_ui`) is the supported operator
  console and reads call history from the engine admin API. The separate
  `conviflow.operator` loopback JSON/HTML service on port 8088 (systemd
  `convi-flow-operator.service`) remains a dependency-free local data/API
  surface for agents, providers, and call CRUD; it is not proxied by the
  console and is not required for Call History. Retire or fold its
  agent/provider endpoints into the engine admin API when matching UI pages
  ship. Focused tests: 161 `tests/conviflow`, 50 `tests/admin_ui`, 8 frontend
  cases plus production build.
