# Convi-Flow deployment and rollback

**Developed By Ernest Manamela**

> **Runbook and limited target evidence.** Nothing in this document authorizes a
> live change. Obtain explicit approval before installing a module or route,
> starting or reloading a service, changing DNS or certificates, exposing public
> media, or placing a call. The repository examples perform none of those actions.

## About Convi-Flow

Convi-Flow is a standalone voice-agent service for FusionPBX/FreeSWITCH
telephone systems. It answers inbound calls, listens to the caller,
transcribes speech to text, generates a reply with a large language model,
synthesizes that reply back to speech, and plays it into the call — all in
real time over a single WebSocket media connection per call.

The service is a single Python process that sits between the PBX and two
upstream providers:

- **VoiceStudio** (or any compatible STT/TTS HTTP service) handles speech
  recognition and speech synthesis.
- **Any OpenAI-compatible chat model** handles the reasoning/reply step.

FreeSWITCH answers the call and forks its audio to Convi-Flow through the
`mod_audio_fork` module. Convi-Flow runs a per-call loop: greet, listen,
transcribe, reason, speak, repeat — until the caller hangs up, says a hangup
phrase, or the service shuts down. Call control (hangup) goes back to
FreeSWITCH over ESL using the exact channel UUID from the call metadata.

The service is designed to be deployed alongside an existing PBX without
replacing it: it opens no public port by default, keeps all listeners on
loopback, stores no secrets in configuration files, and fails closed until a
license-verified media module is explicitly enabled. Public exposure is a
separate, approved nginx step.

For a full description of what Convi-Flow is used for, its architecture, and
its design properties, see the [README](../../README.md).

## Current limits and external prerequisites

The source and automated tests do not establish production readiness. Resolve
these prerequisites on the actual target and record which checks remain:

- A separately pinned, license-verified `mod_audio_fork` source revision and a
  build validated against the target FreeSWITCH `1.11.4` installation. No module
  source or binary is vendored. Keep `audio_fork_available: false` until that
  module is installed, loaded, and protocol-checked.
- The FusionPBX tenant/context, a controlled test destination, ESL authorization,
  and confirmation that loopback FreeSWITCH, VoiceStudio, and media listeners do
  not conflict with existing services.
- VoiceStudio STT/TTS endpoints and credentials, plus a separate
  OpenAI-compatible chat-model endpoint, model entitlement, and credential.
  VoiceStudio does not provide the chat-completions route.
- Target-host verification of two-way audio, provider failures, call cleanup,
  concurrency, shutdown, and restart recovery.
- DNS-provider access and a certificate for any approved public hostname. The
  documented `convi-flow.hostedservices.cloud` hostname is planned and currently
  unresolved; its presence in an example is not an availability claim.

## 1. Prepare without changing the target

Use Python 3.11 and an isolated environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp config/convi-flow.example.yaml config/convi-flow.local.yaml
cp .env.example .env
```

The two copied files are ignored by Git. Review the local YAML and keep only
environment variable **names** in it. Provision values through the ignored `.env`
file or the approved process-manager secret store; do not put values in YAML,
shell history, tickets, logs, or public evidence.

Required runtime variables are:

- `FREESWITCH_ESL_PASSWORD`
- `VOICESTUDIO_API_KEY`
- `CONVIFLOW_LLM_API_KEY`

Optional media Basic Auth requires both `CONVIFLOW_MEDIA_USER` and
`CONVIFLOW_MEDIA_PASSWORD`. Leave both unset or empty when authentication is not
part of the reviewed deployment. Do not print the environment or non-quiet
resolved Compose output while real values are present.

Before any separately authorized host stage, record the source revision and
preserve private backups of the active dialplan, module-load configuration,
nginx configuration, service definition, runtime YAML/environment provisioning,
and current container image reference or digest. Keep raw diagnostics, audio,
caller data, and credentials outside Git and public reports.

## 2. Verify locally without opening listeners

Run the complete source checks:

```bash
python3 scripts/validate_conviflow.py
.venv/bin/python -m pytest -q tests/conviflow
.venv/bin/python -m compileall -q conviflow main.py scripts/validate_conviflow.py
.venv/bin/python -m conviflow \
  --config config/convi-flow.example.yaml --check-config
```

The repository validator checks required credit, legacy-branding boundaries,
secret markers, JSON metadata, and local Markdown links. Configuration checking
uses the redacted source example and does not start the service.

Validate Compose with synthetic values only:

```bash
FREESWITCH_ESL_PASSWORD=ci-validation-only \
VOICESTUDIO_API_KEY=ci-validation-only \
CONVIFLOW_LLM_API_KEY=ci-validation-only \
docker compose config --quiet
git diff --check
```

After local secret provisioning, build the container without starting it:

```bash
docker compose --env-file .env config --quiet
docker compose --env-file .env build
```

Compose uses host networking so the container can reach host-loopback
FreeSWITCH and VoiceStudio. It publishes no media port. Review that network model
before substituting another topology.

## 3. Stage the runtime after approval

1. Confirm that the exact approved media module is installed and loaded, its
   protocol matches Convi-Flow, and the target revision and backups are recorded.
2. Review the ignored local YAML, secret presence without exposing values, ESL
   ACL, loopback listeners, provider endpoints, and rollback artifacts.
3. Only after module qualification, deliberately set the **local**
   `audio_fork_available: true`. This flag installs nothing; the source example
   remains `false` and fail-closed.
4. Start the container only through the separately approved change:

   ```bash
   docker compose --env-file .env up -d
   ```

5. Verify the intended revision, loopback-only ESL/media/provider connections,
   bounded startup, and credential-free logs. A running process or open port is
   not evidence of a successful call.

## 3a. Limited target-host installation evidence — 2026-12-01

**Task 4 status: passed scoped re-review at `651fd14a`; Task 5 remains separately qualified below.**

One explicitly authorized installation used Convi-Flow source revision
`3d189a82f73fe57ed0bf6e9a91cf37bef0697662` and the MIT-licensed
`mindigest/mod_audio_fork` source revision
`52c842e944e1b3dbc6bdba328b5d74e173e613db`. The pinned artifact SHA-256 was
`dae67c99f730fe6ddaad3cee7aab98e490436feb2b222980c7afbd18beb428b9`.
The installed artifact had the same hash, and exactly one `mod_audio_fork` entry
was added to the active module list. Build, license, protocol, SBOM, and backup
paths remain in private evidence outside Git.

The private pre-change backup and executable restoration runbook are also retained
outside Git. Backup checksums passed. Nginx, the FreeSWITCH dialplan, and the
reviewed service files matched that backup after installation; no public route,
DNS, certificate, or dialplan change was made.

FreeSWITCH `1.11.4` loaded the module through ESL without an initial full service
restart. `module_exists mod_audio_fork` returned `true`, and `audio_fork_version`
returned module version `0.3.0` with subprotocol `audio.drachtio.org`. Only then
was the ignored local `audio_fork_available` set to `true`; the tracked example
remains `false`.

The canonical Compose path built image
`sha256:14ec42e065c3b2e83514ca34103c6425e8aee09870e52fc327c48f0dcef1d06a`.
Only the three required secret values were provisioned from existing local stores;
optional media authentication remained unset. Compose round-trip comparisons
confirmed that the values matched their sources without printing them. The ignored
`.env` remained mode `0600`. The non-secret, root-owned local YAML required group
`10001` and mode `0640` so the non-root container could read its bind mount.

The container used host networking with no published ports and listened only on
`127.0.0.1:8091`. ESL and VoiceStudio remained on their loopback addresses. A
bounded Docker stop sent SIGTERM and exited with code `0` in under one second;
the media port was closed. A later direct `docker start` returned a running
container and the same loopback listener.

**Controlled rollback verification:** the initial live-unload drill failed.
FreeSWITCH exited with `SIGSEGV` shortly after the unload and systemd restarted
it, leaving a deleted module inode mapped. Live unload must not be repeated. In a
separately approved maintenance window, aggregate call and channel counts were
zero before every stop. A controlled FreeSWITCH stop/start then restored the exact
prior module list and proved the module binary, mapping, Convi-Flow runtime, and
media listener absent. A second controlled stop/start restored the accepted state
and proved the current installed inode was mapped with the pinned hash. No new
crash or automatic restart occurred; the restart counter reset to zero on clean
manual start and remained zero. Bounded Convi-Flow SIGTERM/restart and
loopback-only listening also passed. The executable safety gates and exact private
evidence remain outside Git. No module source patch was made because this
controlled-stop evidence does not establish a specific source defect.

This evidence does not qualify a call or production deployment. No controlled
call route was installed, and no STT, chat-LLM, TTS, two-way media, hangup cleanup,
concurrency, provider-failure, public WSS, or active-call shutdown test was run.
Credential presence and a loopback listener are not provider or call success.

## 4. Qualify a controlled call path after approval

Use the [FusionPBX dialplan guidance](FUSIONPBX_DIALPLAN.md) as a file-only
starting point. Review the tenant/context and install only a controlled test
route with the actual channel UUID in `callUuid`, `mono` or `mixed` 16 kHz audio,
and the reviewed answer/writer behavior.

Verify on the target, with sanitized evidence:

- STT → separate chat LLM → TTS and intelligible two-way audio;
- binary audio, JSON playback/control, and valid and invalid Basic Auth when
  authentication is enabled;
- provider timeout/failure behavior, hangup markers, and final-word audibility;
- caller and assistant hangup, concurrent calls, SIGTERM during activity, and
  restart recovery, with no parked channels or leaked sockets.

Remove or disable the test route after acceptance. Do not promote it to a
production destination without separate approval.

## 4a. Controlled-call evidence — 2026-12-01

**Task 5 status: partial; full conversational qualification failed.** The target
runtime was built from Convi-Flow revision
`3d189a82f73fe57ed0bf6e9a91cf37bef0697662`, with evidence collected against
documentation base `651fd14a7e20ffbaa6b91353a734ca12de88c4da`. The pinned module
was `52c842e944e1b3dbc6bdba328b5d74e173e613db`, with installed SHA-256
`dae67c99f730fe6ddaad3cee7aab98e490436feb2b222980c7afbd18beb428b9`.
Only local loopback calls and private test credentials were used. No production
destination, public listener, DNS, certificate, or public proxy route was added.

| Check | Result and observed evidence |
| --- | --- |
| Isolated route and metadata | **PASS, limited.** A FusionPBX dialplan-store route supplied the actual B-leg UUID in `callUuid`, `mixed` 16 kHz audio, and an `endless_playback` silence writer. A static XML include was not served by the active Lua XML handler. |
| Valid Basic Auth and binary media | **PASS, protocol only.** The module authenticated, negotiated `audio.drachtio.org`, sent real UUID metadata and binary caller frames, and accepted binary TTS greeting frames plus JSON `killAudio`. A controlled prompt reached the STT request body. This is not intelligibility or conversation evidence. |
| Real STT → LLM → TTS | **FAIL.** No transcription returned HTTP 200 and no real chat-completion request followed. VoiceStudio's active large-v3 ASR process was OOM-killed twice; request aliases resolve to that same backend. |
| Provider timeout/failure behavior | **FAIL, not qualified.** Real ASR disconnects and provider retries were observed, but a controlled timeout/failure message and bounded recovery were not completed. |
| Invalid Basic Auth, JSON `playAudio`, hangup markers/final-word audibility, assistant hangup, and concurrency | **SKIPPED.** No preserved live evidence covers these checks. |
| Caller cleanup | **PASS, limited.** Controlled caller-side hangups closed media and cleared the owned channels, including failure-path cleanup; no post-conversation caller hangup was qualified. |
| Active-call SIGTERM and active-call restart | **SKIPPED.** These actions were not run. |
| Post-reboot recovery | **PASS, idle scope.** After an unplanned host reboot, FreeSWITCH was healthy with `NRestarts=0`, the current module inode/hash matched, Convi-Flow ran the recorded image with no published ports, and only `127.0.0.1:8091` listened for media. The real VoiceStudio `/v1/models` route returned the expected STT/TTS models. |

The test route, database entry, route-cache entry, media credentials, and global
channel-variable sources were removed. The accepted private runtime was restored
with media authentication unset and direct loopback VoiceStudio access. Aggregate
calls/channels returned to zero, test taps stopped, and no test sockets remained.
Raw events and recordings remain outside Git.

This evidence does not establish a completed conversation, audible final words,
production readiness, or safe active-call lifecycle behavior. The ASR resource
failure must be resolved before another real conversational attempt. Do not retry
large-v3 ASR on this constrained target without a separately reviewed resource
plan, and retain the historical prohibition on live module unload.

## 5. Stage public WSS after approval

1. Create the approved DNS record only if DNS-provider access exists, then verify
   resolution. Issue and install a certificate for that exact hostname with
   restricted key permissions.
2. Review the [commented nginx example](../../deploy/nginx/convi-flow.conf),
   media authentication, firewall policy, certificate renewal, redaction, and
   rollback. The proxy preserves `/audio` and returns `404` for unrelated paths.
3. Install the reviewed proxy only through the approved change, run `nginx -t`,
   and use the normal approved reload process only if that test passes.
4. Verify TLS without weakening certificate checks, valid and invalid Basic
   Auth, two-way public WSS media, and `/` returning `404`. Public reachability
   alone does not qualify media or calls.

## 5a. Public WSS route evidence — 2026-12-01

**Task 6 status: route published, authenticated, and verified for two-way media
through the public edge. The remaining constraint is speech-engine throughput,
recorded below; no call-level or production-readiness claim is made.**

DNS, certificate, proxy, and authentication were completed on the target host.
The public hostname `convi-flow.hostedservices.cloud` resolves through the
approved DNS provider to Cloudflare, and the zone remains in strict TLS mode.
The certificate covers that exact hostname, was issued through the approved ACME
workflow, has restricted key permissions, and expires on 2027-03-01; key
material was never printed. A pre-change backup of the proxy and certificate
state is retained privately outside Git.

Before publishing, the host proxy configuration was repaired reversibly because
several unrelated virtual hosts referenced missing certificate material. All
referenced lineages were reissued through the approved ACME workflow over IPv4,
`nginx -t` passed, the proxy service started with a zero restart counter, and
all twelve previously broken virtual hosts responded without a `5xx`. The
Convi-Flow virtual host was installed only after that repair.

The published virtual host is media-only:

- exactly `location = /audio` proxies to the Convi-Flow listener on
  `127.0.0.1:8091`, preserving the `/audio` URI;
- WebSocket upgrade headers use a Convi-Flow-owned map, buffering is disabled,
  and read/send timeouts are extended for call duration;
- `location /` returns `404`, so no unrelated path is exposed;
- Basic Auth is enforced by the proxy with a bcrypt `htpasswd` file owned by the
  proxy group at `0640`; the credential was generated once into a private store
  and never printed;
- container-level media authentication remains unset in this deployment, so the
  proxy is the enforcing layer and `Authorization` is forwarded upstream.

| Check | Result and observed evidence |
| --- | --- |
| Public DNS | **PASS.** `A convi-flow.hostedservices.cloud` exists in the approved zone, is proxied, and public answers are Cloudflare edge addresses. |
| Certificate | **PASS.** Exact hostname, Let's Encrypt chain, valid to 2027-03-01; no key material printed. |
| Proxy config validity | **PASS.** `nginx -t` succeeds; proxy active with a zero restart counter; unrelated virtual hosts restored without `5xx`. |
| Root and unrelated paths | **PASS.** `/` returns `404`. `/audio/`, `/audio/extra`, `/v1/models`, `/health`, `/.well-known/security.txt`, and a status path also return `404`. The `404` response carries `server: cloudflare` and no origin version banner. |
| Unauthenticated and bad auth | **PASS.** `/audio` returns `401` with no credentials, with wrong credentials, and for `GET`, `POST`, and `OPTIONS`. |
| Valid auth and WSS upgrade (origin) | **PASS.** Verified locally against the origin address with correct SNI/Host: real WebSocket upgrade returns `101`. |
| Valid auth and WSS upgrade (public) | **PASS.** Through a Cloudflare edge address: `101`, `Sec-WebSocket-Accept` matches the client key, `CF-RAY` present, `server: cloudflare`; the edge certificate is Cloudflare's universal certificate for the zone. |
| Uplink media | **PASS.** The connection accepted the caller metadata JSON and binary uplink frames, before and after playback, and stayed open. |
| Downlink media (origin) | **PASS.** A single authenticated origin connection received the `killAudio` control frame at about 110 s and then **31 230 binary bytes in 10 frames** of L16 downlink audio; the first payload bytes were non-zero PCM samples. |
| Downlink media (public) | **PASS.** The same probe through a Cloudflare edge address received `killAudio` at about 30 s and **31 272 binary bytes in 10 frames**; the socket stayed usable for uplink afterwards. Two-way media through the published route is therefore demonstrated. |

The two-way verification used a deliberately short probe greeting so that the
slow CPU speech engine could finish inside a bounded window. The full production
greeting text was restored immediately afterwards.

### Speech-engine throughput constraint

The target host runs the speech engine on CPU with one worker and no GPU
(`device: cpu`, worker pool of one). Measured on the target:

- a one-word utterance produced about 1.2 s of audio in about 91 s;
- the full configured greeting (about 3 s of audio) took about 219 s, roughly
  72x realtime;
- a second concurrent request was refused with `429` "worker pool is saturated";
- host free memory sat near 200 MiB with the kernel reclaiming pages.

The live configuration therefore raises the speech request timeout to 400 s so
the greeting is not abandoned mid-synthesis, and the failure mode without that
change is a `TimeoutError` in `_speak` with **no** downlink audio at all. This is
a capacity limitation of the target speech deployment, not a proxy, routing, or
authentication defect: a production voice agent on this host needs a CPU-realtime
engine, a GPU, or additional workers before greeting latency is acceptable. The
architecture is unchanged and no code workaround was added.

### Speech provider selection (2026-12-23)

`speech.stt_provider` and `speech.tts_provider` select the providers
independently: VoiceStudio (default in the source configuration), Deepgram for
STT, or ElevenLabs for TTS. The target host now uses Deepgram STT and
ElevenLabs TTS because the CPU-only VoiceStudio path took about 68 s to
synthesize the greeting and about 2m21s to return one empty transcription. Keys
are supplied only through `DEEPGRAM_API_KEY` and `ELEVENLABS_API_KEY` in the
service environment; see `config/convi-flow.example.yaml`. The Agent `voice`
field overrides the configured TTS voice/voice id.

To roll this stage back, disable the Convi-Flow virtual host and use the normal
approved proxy reload only after `nginx -t` succeeds, or restore the private
pre-change proxy backup. Remove the proxy credential file and rotate the
credential if exposure is suspected. DNS and certificate changes may remain in
place because they do not by themselves expose media. Do not leave an
unauthenticated or unverified media endpoint active.

## 6. Roll back a failed stage

Use the private backups captured before the stage. Stop new exposure first, then
restore the previous known-good state through the normal reviewed process:

1. Disable the controlled test route or restore the prior dialplan. If public
   exposure fails, remove the new proxy route rather than leaving an
   unauthenticated or unverified endpoint active.
2. Restore the previous nginx configuration, run `nginx -t`, and reload only
   through the approved process after a successful test. Restore DNS or
   certificate changes only when that stage changed them and restoration is
   required; certificate or DNS changes alone do not roll back the runtime.
3. Stop the new Convi-Flow runtime through the approved service process. Restore
   the previous local YAML and secret provisioning without printing values,
   select the recorded previous image reference or digest, and recreate only if
   a previous Convi-Flow runtime existed. Otherwise leave the new service stopped.
4. If the media-module stage must be reversed, restore the previous module
   artifact and module-load configuration through the reviewed FreeSWITCH change
   process. Do not exchange an unverified module for another unverified module.
5. Confirm that the new test/public route is gone, only intended loopback
   listeners remain, and the restored configuration passes its checks. Repeat
   smoke or controlled-call verification only with the required approval.

Retain private evidence needed to explain the rollback. Do not delete operator
state, caller evidence, or secret stores as an improvised rollback action.

## 7. Operator admin API

The service can expose an optional, authenticated operator admin API for the
Convi-Flow operator console. It is fail-closed and disabled by default:

- Enable it only in the ignored local configuration with
  `service.admin_enabled: true` **and** both
  `CONVIFLOW_ADMIN_USER` / `CONVIFLOW_ADMIN_PASSWORD` environment variable
  names. Configuration validation refuses an enabled admin API without paired
  credential names, and startup refuses to open the listener when the resolved
  values are missing.
- The listener binds `service.host:service.port` — loopback by default. Do not
  expose it publicly without a separately reviewed authenticated proxy change;
  the public media vhost intentionally returns `404` for everything except
  `/audio`.
- Every endpoint requires Basic Auth. Responses contain environment variable
  names, never their values, and every returned log line passes through the
  same credential redaction used for provider URLs.

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/admin/health` | GET | Liveness with valid credentials. |
| `/admin/status` | GET | Version, uptime, active calls, bounded VoiceStudio and ESL reachability checks (2 s timeouts), redacted configuration. |
| `/admin/logs?lines=N` | GET | Last N (default 200, maximum 1000) redacted in-process log lines. |
| `/admin/config` | GET | Redacted configuration and whether the config path is writable. |
| `/admin/config/validate` | POST | Validate YAML text with the production loader without applying it. Body: `{"yaml": "..."}`. |
| `/admin/restart` | POST | Graceful stop, then a controlled process exit. The Compose `restart: unless-stopped` policy relaunches the container with the new configuration. |
| `/admin/calls?limit=N&offset=M&agent=SLUG` | GET | Newest-first call history from `operator.calls_db` (default limit 50, maximum 500, non-negative offset, optional agent filter bounded to 128 characters). Returns lifecycle fields only — stored metadata is never included. `503` when call persistence is not configured. |
| `/admin/calls/summary` | GET | Total calls and outcome counts. `503` when call persistence is not configured. |
| `/admin/calls/{uuid}` | GET | One call by canonical lowercase UUID (`400` for invalid UUIDs, `404` when absent). `503` when call persistence is not configured. |
| `/admin/tool-calls?limit=N&offset=M&call_uuid=UUID&tool=NAME` | GET | Newest-first tool execution history from the call database (same bounds as call history). `503` when call persistence is not configured. |
| `/admin/tool-calls/summary` | GET | Tool execution counts by status. `503` when call persistence is not configured. |
| `/admin/tools` | GET | Telephony tool catalog (name, description, argument schema) from the engine registry. |
| `/admin/agents` | GET, POST | List Agents or create one. `503` when `operator.agents_db` is not configured. |
| `/admin/agents/{slug}` | GET, PATCH, DELETE | Read, update, or delete one Agent (`404` when absent). `503` when `operator.agents_db` is not configured. |

Restart behavior and boundaries:

- The runtime configuration file is mounted read-only by design, so the admin
  API **validates** configuration but does not write it. Writing the local
  configuration file is owned by the Admin UI backend's reviewed write path
  (validate through the engine, bounded atomic replace, then restart), or by a
  deliberate operator action followed by `POST /admin/restart`.
- Call history endpoints read the `CallStore` at `operator.calls_db`; when that
  setting is absent they return `503` rather than inventing an empty history.
  `CallStore` uses SQLite WAL so the engine, the local operator service, and
  the admin read path can share the database safely; access within the engine
  process is additionally serialized with a lock. Tool execution records live
  in the same database and keep only a bounded detail string, never raw media
  or credentials.
- Agent endpoints read and write the `AgentStore` at `operator.agents_db` and
  validate `tools_policy` against the tool registry on create and update; an
  unknown tool or malformed option is rejected with `400`. They return `503`
  when the setting is absent. The same database can be shared with the local
  operator service, and access within the engine process is serialized.
- `POST /admin/restart` drops active calls as part of a graceful stop. Use it
  only with zero active calls or with explicit operator intent; the status
  endpoint's call list is the check.
- Rolling the admin API back is a one-line revert: set
  `service.admin_enabled: false` and restart the service through the normal
  approved process.

### 7a. Operator console service

`admin_ui/` holds the optional operator console: a Vite/React frontend served by
a FastAPI backend (`convi_ui`). It is a separate Compose service under the
`admin-ui` profile, so the default deployment is unchanged.

```bash
docker compose --profile admin-ui build convi-ui
docker compose --profile admin-ui up -d convi-ui
```

- The backend listens on `127.0.0.1:3003` by default. A non-loopback bind is
  refused unless `CONVIFLOW_UI_ALLOW_REMOTE=1` is set; do not set it without a
  separately reviewed authenticated proxy in front of the console.
- Sign-in uses `CONVIFLOW_ADMIN_USER` / `CONVIFLOW_ADMIN_PASSWORD`, the same
  credentials as the engine admin API. Provision both before starting the
  service; it exits with status `2` when either is missing.
- `CONVIFLOW_UI_SESSION_SECRET` signs the session cookie. When it is empty the
  backend generates an ephemeral key at startup, so a container restart signs
  operators out.
- `CONVIFLOW_UI_SECURE_COOKIE=1` marks the session cookie `Secure`. Set it
  only when the console is reached through a TLS-terminating authenticated
  proxy; the loopback default is plain HTTP, where a `Secure` cookie still
  works but adds nothing.
- The backend reaches the engine admin API at `CONVIFLOW_ADMIN_API_URL`
  (`http://127.0.0.1:8090` by default). The engine admin listener must be
  enabled and reachable for status, logs, validation, and restart.
- The Compose service mounts the repository `config/` directory read-write,
  because applying a configuration uses a temporary file plus an atomic rename;
  a single-file mount cannot be replaced atomically. The engine keeps its own
  read-only single-file mount.
- Applying a configuration validates it through the engine, writes the file
  atomically, then calls `POST /admin/restart`. The console asks for
  confirmation first because the restart drops active calls.
- The console is not exposed by the public media vhost; only `/audio` is
  published there. Local access is through `http://127.0.0.1:3003` or an SSH
  tunnel.
- Pages: Dashboard, Call History (summary cards, agent filter, bounded
  pagination over `/admin/calls`), Configuration, and Logs. The Call History
  page reads the engine admin API directly; it does not depend on the separate
  operator service below.
- The security posture of the console — auth, session, proxy allowlist,
  config-write path, container hardening, and the staging checklist — is
  reviewed in the [Admin UI security review](ADMIN_UI_SECURITY.md).

### 7b. Separate operator data service

`conviflow/operator` also exposes a dependency-free, loopback-only JSON and
minimal HTML service (`python -m conviflow.operator`, default `127.0.0.1:8088`;
the systemd unit `convi-flow-operator.service`). It serves `/api/agents`,
`/api/providers`, and `/api/calls` against SQLite files under
`/var/lib/convi-flow`.

- `admin_ui` (`convi_ui`) is the supported operator console. It is not a client
  of this service: agent/provider pages arrive only when matching engine
  capabilities exist, and call history is read from the engine's authenticated
  `/admin/calls` endpoints.
- The port 8088 service shares the calls database with the engine when
  `operator.calls_db` points at `/var/lib/convi-flow/calls.db`. Do not expose
  it beyond loopback; when non-loopback binding is requested it requires
  `CONVIFLOW_ADMIN_USER`/`CONVIFLOW_ADMIN_PASSWORD` and fails closed otherwise.
- Setting `operator.agents_db` (for example `/var/lib/convi-flow/agents.db`)
  lets the engine read the default Agent's validated `tools_policy` for in-call
  telephony tools. `freeswitch.domain` supplies the domain used by
  extension-status lookups. Both are optional; without them no tool is
  enabled.
- Treat it as a local compatibility/data surface rather than a second
  console; retire it or fold its agent/provider operations into the engine
  admin API when those UI pages ship.

## Evidence boundary

Report exact commands, source revision, target revision, and observed results.
Distinguish automated source checks from target-host, public-route, and call
checks. Missing DNS access, provider entitlement, module validation, or host
access is an external blocker to report, not something to simulate.
