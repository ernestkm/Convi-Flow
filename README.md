# Convi-Flow

**Developed By Ernest Manamela**

Convi-Flow is a standalone voice-agent service for FusionPBX and FreeSWITCH
telephone systems. It answers inbound calls, listens to the caller, transcribes
speech to text, generates a reply with a large language model, synthesizes that
reply back to speech, and plays it into the call — all in real time over a
single WebSocket media connection.

## What Convi-Flow does

A caller dials an extension or DID that is routed to Convi-Flow. FreeSWITCH
answers the call and forks its audio to Convi-Flow through `mod_audio_fork`.
Convi-Flow then runs a continuous loop for the life of that call:

1. **Greets** the caller with a configurable opening line.
2. **Listens** — buffers caller PCM audio, waits for a short silence, and
   detects when the caller has finished speaking.
3. **Transcribes** the captured speech with a speech-to-text engine
   (VoiceStudio by default).
4. **Reasons** — sends the transcript plus conversation history to any
   OpenAI-compatible chat model and receives a text reply.
5. **Speaks** — synthesizes the reply to PCM audio with a text-to-speech
   engine and streams it back to FreeSWITCH in 100 ms binary frames.
6. **Repeats** until the caller says a hangup phrase, the peer disconnects, or
   the service shuts down. A no-input watchdog reprompts callers who go silent
   and ends the call after repeated silence, so dead calls cannot linger.

The entire exchange stays on one half-duplex WebSocket per call: caller audio
flows up, agent audio flows down, and control messages (`killAudio`, `mark`,
`clearMarks`, `disconnect`) travel as JSON text frames alongside the binary
audio.

## Who it is for

Convi-Flow is for operators of FusionPBX/FreeSWITCH PBX systems who want an
AI voice agent that:

- runs as a single, independently deployable Python service alongside the PBX,
- keeps all media on loopback by default (no public port is opened by the
  service itself),
- works with any OpenAI-compatible chat provider rather than locking to one
  vendor,
- separates speech (STT/TTS) from reasoning (LLM) so each can be swapped or
  scaled independently,
- fails closed — it refuses to start until a license-verified media module is
  explicitly enabled,
- carries no secrets in configuration files — only environment variable names.

Typical uses include after-hours call answering, appointment or order intake,
information lookup, and call triage that hands off to a human. Convi-Flow does
not include a call-center CRM or contact database; it is the voice
conversation layer that a PBX operator connects to their existing systems.

## Architecture at a glance

```text
   Caller
     │  SIP
     ▼
┌─────────────┐   ESL (call control)   ┌──────────────────┐
│  FusionPBX  │◀──────────────────────▶│                  │
│  FreeSWITCH │                         │   Convi-Flow     │
│             │   mod_audio_fork        │   (Python 3.11)  │
│             │   WebSocket /audio      │                  │
│             │◀───────────────────────▶│  ┌────────────┐  │
└─────────────┘                         │  │ VoiceStudio│  │  STT + TTS
                                        │  │  :3900     │  │
                                        │  └────────────┘  │
                                        │  ┌────────────┐  │
                                        │  │  LLM       │  │  OpenAI-compatible
                                        │  │  (any)     │  │  chat completions
                                        │  └────────────┘  │
                                        └──────────────────┘
```

- **FreeSWITCH / FusionPBX** — the PBX. Answers the call, forks media to
  Convi-Flow, and receives hangup commands via ESL.
- **`mod_audio_fork`** — the FreeSWITCH module that carries bidirectional L16
  audio over a WebSocket. Pinned to a license-verified build; not vendored in
  this repository.
- **Convi-Flow** — the service in this repository. Owns the per-call
  conversation loop, buffering, transcription, LLM calls, synthesis, and
  playback.
- **VoiceStudio** — speech-to-text and text-to-speech over a local HTTP API.
- **LLM provider** — any OpenAI-compatible `/v1/chat/completions` endpoint.
  VoiceStudio is not the LLM.

## Key design properties

| Property | How it works |
| --- | --- |
| Fail-closed startup | `audio_fork_available: false` in the shipped example; the service raises `ConfigError` and refuses to bind while it is false. |
| Loopback-only by default | ESL, media listener, and VoiceStudio all default to `127.0.0.1`. Public exposure is a separate, approved nginx step. |
| No secrets in YAML | Configuration stores only environment variable *names*; values are resolved at point of use. |
| Provider-agnostic LLM | Any OpenAI-compatible chat endpoint works; the model name and base URL are configuration. |
| Pluggable speech | STT and TTS are selected independently: VoiceStudio by default, Deepgram STT and ElevenLabs TTS when configured. |
| Half-duplex per call | One WebSocket per call; caller audio up, agent audio down, control as JSON. |
| Bounded waits | Timeouts on ESL commands, TTS/LLM HTTP calls, and idle/silence detection prevent stuck calls. |
| Call-scoped cleanup | Hangup targets the exact channel UUID from the initial metadata; no broad or guessed cleanup. |
| Reversible deployment | Every stage (module install, route, DNS, certificate, public proxy) has a documented rollback. |

## Status

The source includes fail-closed configuration, media-session handling, provider
clients, deployment examples, and focused automated tests (304 Python tests
and 98 subtests, plus 12 frontend Vitest cases). Controlled target checks
established authenticated two-way binary media over the public WSS route, but
the real STT path was capacity-limited on the target host (CPU-only speech
engine, ~72× realtime) before a full conversation completed. No
production-readiness or successful-conversation claim is implied. The source
example keeps `audio_fork_available` as `false`; a private runtime may enable
it only after a pinned, license-verified media module is installed and
validated on the target.

The service also includes an optional, authenticated, loopback operator admin
API (status, active calls, call history, logs, config validation, controlled
restart), disabled by default and documented in the
[deployment runbook](docs/CONVI_FLOW/DEPLOYMENT.md). When `operator.calls_db`
is configured, the engine records call lifecycle rows in SQLite and exposes
bounded, metadata-free call history and summary endpoints.

The engine also includes a bounded tool registry (`conviflow/tools.py`) with
`transfer`, `extension_status`, `voicemail`, `send_dtmf`, `hangup`, and
`http_lookup`. Transfers can additionally require the destination to be
registered before the call is handed off. A tool runs only when an Agent's
`tools_policy` enables it, and its destinations and arguments must pass
validation: transfer is limited to the policy's allowlisted extensions (or an
explicit `mode: any`) and uses `uuid_transfer`; extension status reads
`sofia_contact` for registration. Policies are validated when an Agent is
created or updated, so a malformed policy is rejected instead of silently
enabling call control.

When `operator.agents_db` is configured, the engine loads the default Agent (or
the Agent named by `?agent=<slug>` on the media URL),
uses its prompt, greeting, and voice for the call, and lets the LLM request
those tools during a call (bounded to four tool rounds). A disabled default
Agent is ignored, and an unsupported provider falls back to VoiceStudio with a
warning.
`http_lookup` only calls endpoints declared in the Agent policy, substitutes
URL placeholders with percent-encoded values, refuses redirects, and caps the
response at 64 KiB (4000 characters returned to the model).
Every execution is recorded in the call database (tool, status, and a bounded
detail string) and exposed through `/admin/tool-calls` for the console.
A successful transfer or voicemail handoff ends the Convi-Flow media session
without hanging up the channel it handed off. `freeswitch.domain` supplies the
domain for extension and voicemail lookups. Both settings are optional and fail
closed: without an Agent policy no tool is available. The `voicemail` tool
transfers the call to an operator-configured voicemail destination
(`extension`, with optional `dialplan`/`context`; for example FusionPBX's
`*99<extension>` direct-to-mailbox code), so messages land in the PBX's own
mailbox instead of a parallel voicemail index.

## Roadmap

An operator **Admin UI** (login, dashboard, configuration, logs, call activity)
is being delivered per the project owner's 2026-12-01 decision, by porting and
rebranding the inherited upstream console against Convi-Flow's own engine and
configuration. `admin_ui/frontend` is the Convi-Flow-identity shell (login,
dashboard, call history, config editor, log viewer), and `admin_ui/backend`
is a FastAPI service that hosts the built assets, signs session cookies
against the admin credentials, proxies bounded admin-API reads including call
history, and applies configuration through the engine admin API (validate,
atomic write, controlled restart). It ships as an optional `admin-ui` Compose
profile service bound to loopback; the engine deployment itself stays headless
unless that profile is started. Call History, Agents, and Tools are the
capability-linked pages delivered so far, reading the engine's authenticated
`/admin/calls`, `/admin/agents`, and `/admin/tools` endpoints directly; the
separate `conviflow.operator` service on loopback 8088 remains a local
JSON/HTML data surface and is not proxied by the console. Realtime-provider
pages land as those engine capabilities ship.
The full menu of upstream features under consideration, with effort
estimates, is in the
[upstream feature gap analysis](docs/superpowers/specs/2026-12-01-upstream-feature-gap-analysis.md).

## Repository layout

- `conviflow/` — service, configuration, ESL, media, and provider implementation.
- `conviflow/operator/` — optional loopback operator data API and SQLite stores
  for agents, providers, and call history.
- `tests/conviflow/` — isolated tests using synthetic data and local fakes.
- `admin_ui/frontend/` — Admin UI frontend (Vite, React, TypeScript, Vitest).
- `admin_ui/backend/` — Admin UI backend (`convi_ui`): serves the built
  console, signs session cookies, proxies the allowlisted admin API, and owns
  the configuration write path. See the
  [Admin UI security review](docs/CONVI_FLOW/ADMIN_UI_SECURITY.md).
- `config/convi-flow.example.yaml` — non-secret source configuration.
- `deploy/nginx/convi-flow.conf` — commented public WSS example.
- `docs/CONVI_FLOW/` — dialplan, deployment, rollback, and migration guidance.
- `scripts/validate_conviflow.py` — branding, secret-marker, and local-link checks.

## Local setup

Python 3.11 is required.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp config/convi-flow.example.yaml config/convi-flow.local.yaml
cp .env.example .env
```

Both copied files are ignored by Git. Keep credentials in environment variables
or the local ignored `.env` file used by your process manager. Never put
credential values in YAML or commit `.env`. The example references these required
values:

- `FREESWITCH_ESL_PASSWORD`
- `VOICESTUDIO_API_KEY`
- `CONVIFLOW_LLM_API_KEY`

Optional media Basic Auth uses `CONVIFLOW_MEDIA_USER` and
`CONVIFLOW_MEDIA_PASSWORD` together.

Validate the redacted configuration without opening listeners:

```bash
.venv/bin/python -m conviflow \
  --config config/convi-flow.local.yaml --check-config
```

## Verification

```bash
python3 scripts/validate_conviflow.py
.venv/bin/python -m pytest -q tests/conviflow
.venv/bin/python -m compileall -q conviflow main.py scripts/validate_conviflow.py
.venv/bin/python -m conviflow \
  --config config/convi-flow.example.yaml --check-config
```

The repository validator includes the local Markdown link checker. Validate
Compose with synthetic values, never real credentials in shell history:

```bash
FREESWITCH_ESL_PASSWORD=ci-validation-only \
VOICESTUDIO_API_KEY=ci-validation-only \
CONVIFLOW_LLM_API_KEY=ci-validation-only \
docker compose config --quiet
git diff --check
```

## Container build

Copy `.env.example` to `.env`, provision values locally, and create
`config/convi-flow.local.yaml`. Compose mounts that file read-only at runtime.
Build and validate without starting a listener:

```bash
docker compose --env-file .env config --quiet
docker compose --env-file .env build
```

Start the service only after host-specific module, provider, network, and rollback
review is complete and the local configuration deliberately enables media:

```bash
docker compose --env-file .env up -d
```

The container uses host networking to reach loopback FreeSWITCH and VoiceStudio
services. No media port is published. Review this model before using another
container network.

## Deployment and rollback boundaries

Follow the [deployment and rollback runbook](docs/CONVI_FLOW/DEPLOYMENT.md) for
staged runtime review, controlled-call qualification, public WSS, restoration
order, and unresolved external prerequisites. Also read the
[FusionPBX dialplan guidance](docs/CONVI_FLOW/FUSIONPBX_DIALPLAN.md) and
[commented nginx example](deploy/nginx/convi-flow.conf).

Module installation, route or service changes, DNS, certificate issuance, public
routing, and controlled calls require separate approval and target-host
verification. The examples perform no live changes. No media module is vendored,
and no production-readiness or successful-call claim is made.

See [migration boundaries](docs/CONVI_FLOW/MIGRATION.md),
[contributing](CONTRIBUTING.md), [security](SECURITY.md), and the
[attribution notice](NOTICE.md).