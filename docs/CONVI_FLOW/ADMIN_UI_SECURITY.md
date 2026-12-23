# Admin UI security review

**Developed By Ernest Manamela**

Review of the operator console delivered by the Admin UI port (Tasks 1–5):
the `convi_ui` backend in `admin_ui/backend/`, the built frontend it serves,
`admin_ui/Dockerfile`, and the `convi-ui` Compose service. Status: reviewed
with the hardening fixes below applied; remaining items are accepted
limitations or explicitly deferred, none blocking loopback operation.

## Method

Line-by-line review of the five backend modules, the container and Compose
definitions, and the frontend session code, against the repository invariants
(fail-closed defaults, loopback bindings, env-var-name secrets, bounded
waits). Every control claim below is backed by a focused test or by the local
verification run recorded at the end of this document. No target-host
deployment was performed as part of this review; target-host claims require
their own evidence.

## Confirmed architecture decisions

- **No Docker authority.** The console never receives the Docker socket or
  any container-control capability. Restarting the engine goes through the
  engine's own authenticated `POST /admin/restart`, so blast radius stays
  inside the admin API contract.
- **No CORS.** The console is a same-origin SPA and the backend registers no
  CORS middleware, so cross-origin JavaScript cannot read its responses.
- **Loopback by default.** `CONVIFLOW_UI_HOST` defaults to `127.0.0.1`; a
  non-loopback bind is refused unless `CONVIFLOW_UI_ALLOW_REMOTE=1` is set,
  which is only sanctioned behind a separately reviewed authenticated proxy.
- **Server-side credentials only.** The backend injects its own Basic Auth
  credentials when calling the engine; no browser-supplied `Authorization`
  header is ever forwarded, and the proxy response path returns only status,
  content type, and body (no upstream headers).

## Verified controls

| Area | Control | Evidence |
| --- | --- | --- |
| Sign-in | `hmac.compare_digest` on username and password independently; no short-circuit | `convi_ui/auth.py`, `test_app.py` |
| Session | Signed, timed cookie (`itsdangerous`), `HttpOnly`, `SameSite=Lax`, `Secure` configurable; ephemeral secret unless `CONVIFLOW_UI_SESSION_SECRET` is provisioned | `test_auth.py` |
| Brute force | Bounded throttle: 5 failures → 15 min lockout, per client address, 1024-key cap | `test_app.py` |
| Proxy | Exact allowlist for fixed GET/POST routes plus a read-only GET pattern limited to `/admin/calls/summary` and canonical UUID `/admin/calls/{uuid}`; unknown paths 404; 256 KiB body cap | `test_app.py` |
| Call history | Authenticated engine read endpoints, `limit` 1–500, non-negative `offset`, agent filter capped at 128 chars, newest first, stored metadata excluded; `503` when call persistence is unconfigured; `CallStore` serializes shared SQLite access with a lock and 5 s busy timeout | `test_admin.py`, `test_operator_calls.py`, `test_app.py` |
| Config write | Engine validation first, then bounded atomic replace (temp file + `os.replace` + directory fsync, mode preserved, UTF-8), then explicit restart | `test_config_store.py`, `test_app.py` |
| Static files | Path resolution confined to the distribution root (symlink and `..` safe) | `test_resolve_static_blocks_traversal` |
| Headers | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on API paths, plus Content-Security-Policy (below) | `test_app.py`, live curl |
| Container | Non-root uid 10002, read-only root filesystem, tmpfs `/tmp`, `cap_drop: ALL`, `no-new-privileges`, `admin-ui` profile (not started by default) | `admin_ui/Dockerfile`, `docker-compose.yml` |
| Secrets | Values live only in environment; never logged; the runtime config file holds environment variable names by policy, so the unredacted file view exposes no secrets | `settings.py`, config policy |

The config file view (`GET /admin/config/file`) returns the file text without
engine-side redaction. This is deliberate — the file is the write target and
redacting it would corrupt round-trips — and is safe because the repository
policy forbids literal secrets in tracked or runtime configuration. If an
operator writes a literal secret into the local config, the console will
display it to any signed-in operator; the fix is policy compliance, not code.

## Hardening applied during this review

1. **Content-Security-Policy.** The backend now sends
   `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
   img-src 'self' data:; font-src 'self'; connect-src 'self';
   object-src 'none'; base-uri 'none'; frame-ancestors 'none';
   form-action 'self'`. To make `script-src 'self'` honest, the pre-paint
   theme script moved from an inline block in `index.html` to the external
   `public/theme.js`; the production build contains no inline scripts.
2. **Oversized apply payloads rejected locally.** `POST /admin/config/apply`
   now rejects YAML above the shared 256 KiB cap with `422` before anything
   is forwarded to the engine.

Both controls have focused tests (`test_content_security_policy_header`,
`test_config_apply_rejects_oversized_yaml_before_engine`).

## Accepted limitations

- **Throttle keying.** Failed sign-ins are counted per client address. Behind
  a reviewing proxy every visitor shares one address, so an attacker can lock
  operators out (denial of service) but cannot gain access. At loopback
  exposure this is moot; revisit only if the console is ever proxied.
- **Logout is client-side.** Signed session tokens stay valid until expiry
  (12 h default, bounded 5 min–7 days); there is no server-side revocation
  list. Restarting the container with an ephemeral session secret signs every
  operator out at once.
- **Restart ambiguity.** After a config write, an unreachable engine counts as
  restarted, because the engine drops the connection as it exits. A genuinely
  dead engine is indistinguishable from a restarting one at that instant; the
  console's status page (bounded engine checks) is the operator's follow-up
  check, and the compose `restart: unless-stopped` policy relaunches it.
- **HEAD on `/` returns 405.** Cosmetic; browsers navigate with GET.
- **Dev server unaffected.** The CSP is a property of the serving backend;
  the Vite dev server does not enforce it and does not need to.

## Deferred (recommended follow-ups, not required for loopback operation)

- Rate-limit or audit-log aggregation if the console is ever published beyond
  loopback/VPN. Public exposure remains a separately approved change with its
  own DNS/certificate/proxy review, as recorded in the deployment runbook.

## Scope boundary with the standalone operator service

The supported console is `admin_ui`/`convi_ui`. It reads call history through
the engine's authenticated `/admin/calls` endpoints and never calls the
separate `conviflow.operator` JSON/HTML service on port 8088. That service
remains a loopback-only local data surface (agents, providers, call CRUD) and
is outside this proxy's allowlist; its simpler tokenless loopback posture is
not inherited by the console. If an operator exposes 8088 beyond loopback, its
own fail-closed credential gate applies — do not treat it as a second console
or publish it.

## Deployment staging checklist (target host)

Run in order; each step is reversible by stopping the profile-scoped service.
Nothing below has been executed on a target host as part of this review.

1. `docker compose --profile admin-ui build convi-ui` on the target.
2. Provision `CONVIFLOW_ADMIN_USER` / `CONVIFLOW_ADMIN_PASSWORD` (and
   optionally `CONVIFLOW_UI_SESSION_SECRET`) through the approved secret
   mechanism; confirm `.env` is not tracked.
3. `docker compose --profile admin-ui up -d convi-ui`.
4. Confirm the listener is loopback-only (`ss -tlnp | grep 3003`) and that the
   engine admin API is enabled and reachable at `127.0.0.1:8090`.
5. Access via SSH tunnel (`ssh -L 3003:127.0.0.1:3003 <host>`); do not
   publish the port.
6. If the console is ever served through a TLS-terminating authenticated
   proxy, set `CONVIFLOW_UI_SECURE_COOKIE=1` in that deployment.

## Local verification evidence (this review, not target-host evidence)

- Backend suite: 50 passed (`tests/admin_ui`), including the two review
  controls and the call-history proxy/session checks.
- Frontend: typecheck, production build, and 8 Vitest cases pass, including
  call-history rendering, filtering, and pagination; `dist/index.html`
  contains no inline scripts after the theme-script move.
- Service/admin suite: 161 passed with 29 subtests (`tests/conviflow`),
  including call-history authentication, bounds, unconfigured-store `503`,
  UUID validation, and concurrent `CallStore` access.
- Served stack on `127.0.0.1:3999` with synthetic credentials: headless
  Chromium rendered the sign-in page with zero Content-Security-Policy
  violations; `POST /auth/login` returned 200 and the issued cookie
  authenticated `GET /auth/session`; `theme.js` served as `text/javascript`.
  Raw evidence kept in the operator's private scratch space, not the
  repository.
