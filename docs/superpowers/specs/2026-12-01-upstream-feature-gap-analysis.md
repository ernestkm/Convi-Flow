# Convi-Flow upstream feature gap analysis

**Developed By Ernest Manamela**

> **Planning document, not implementation evidence.** Nothing listed here is
> built, wired, or deployed. Each area needs its own tests, review, and gated
> delivery before any claim is made.

## Purpose and source

On 2026-12-01 the project owner directed that the upstream voice-agent
project's Admin UI is part of what Convi-Flow needs, and asked for a complete
list of anything else from that project that should also become part of this
project. This document is that list, with effort estimates, so the owner can
pick items one at a time.

Source audited: `git@github.com:hkjarral/AVA-AI-Voice-Agent-for-Asterisk.git`
(upstream tag `v7.7.5`, HEAD `838606b9`, cloned read-only on 2026-12-01,
1,298 files). This file is a deliberate exception to the legacy-branding scan
because it must name upstream components precisely; the validator still enforces
credit, secret, and link checks on it.

Convi-Flow baseline at the same date: `main` at `ccec0a9f` — 2,213 LOC service
(`conviflow/`) + 1,342 LOC tests (`tests/conviflow/`), plus documented
deployment evidence for the public authenticated WSS route.

## Decision already made

- **Full Admin UI port (chosen by owner).** Staged by dependency: UI pages whose
  engine capabilities do not exist yet are delivered when those capabilities
  ship. See the port plan below.
- Everything else in this document is **optional until the owner selects it**.

Effort scale used below (agent-executed with focused tests, human review per
repository policy): **S** ≤ 1 day, **M** 2–5 days, **L** 1–2 weeks, **XL** more
than 2 weeks.

## Gap inventory

### 1. Admin UI — CHOSEN, port required

Upstream: `admin_ui/` — FastAPI backend (23 API modules, ~33,500 LOC backend
incl. services; auth 364 LOC) + React 18 / Vite / Tailwind frontend (258 TS/TSX
files, 75,341 LOC) + 21,974 LOC backend tests; port 3003; Docker-socket
container management; one-time admin password; uvicorn peer-aware HTTP.

What Convi-Flow has: nothing. Headless service only; `/` intentionally 404s.

What the port requires:

- **Convi-Flow service additions (dependency of any UI):** authenticated local
  status/health API exposing live sessions and call state, log access with
  redaction, config read/apply using the existing `load_settings` validation,
  and a reviewed restart path. Effort **M**. These APIs are useful without the
  UI and are the right first commit.
- **Frontend port and rebrand:** shell, routing, login, dashboard, config
  editor; strip inherited branding, imagery, and pages without Convi-Flow
  counterparts. Effort **L**.
- **Backend adaptation:** FastAPI app managing `config/convi-flow.yaml` (the
  real schema: service, freeswitch, voicestudio, llm, conversation), sessions,
  logs, and health — not the upstream engine's provider/pipeline/agent schema,
  which Convi-Flow does not have. Effort **L**.
- **Security review:** upstream binds `0.0.0.0:3003` and holds the Docker
  socket; Convi-Flow invariants require loopback binding plus the approved
  authenticated proxy pattern, and explicit approval gates for any container
  control. Secrets remain env-var names everywhere. Effort **M**.

Realistic total for a usable v1 managing what exists today: **3–5 weeks**,
growing as engine capabilities land. Call-history, agent, and tools pages
arrive only with areas 2, 6, and 7.

### 2. Engine core — conversation/runtime capabilities

Upstream: `src/engine.py` (26,362 LOC monolith), `core/streaming_playback_manager.py`
(4,699), `transport_orchestrator.py` (890), `playback_manager.py` (689),
`no_input_watchdog.py` (629), `session_store.py` (581), `call_history.py`
(1,428), `outbound_store.py` (1,858), `vicidial_store.py` (1,492),
`legacy_agent_migration.py` (590), `post_call_summary.py`, live-status
publisher. Convi-Flow: `conversation.py` (256 LOC) half-duplex loop.

| Capability | Value for Convi-Flow | Effort | Needed by UI page |
| --- | --- | --- | --- |
| Streaming playback + barge-in (caller interruption) | High — natural conversation; current loop plays whole utterances and discards caller audio while speaking | L–XL | — |
| No-input watchdog (silence timeout, reprompt) | High — stuck-call prevention | S–M | — |
| Call history persistence (SQLite) + post-call summary | High — operator visibility | M–L | CallHistory |
| Session store / reconnect handling | Medium | M | Dashboard |
| Live status publisher | Medium — feeds dashboard live view | S–M | Dashboard |

Recommended next after the UI: **no-input watchdog**, then **call history**,
then **barge-in**.

### 3. Transports

Upstream: ARI client (1,714 LOC), AudioSocket, ExternalMedia RTP (585),
Asterisk WebSocket (934), `transport_orchestrator.py`. Convi-Flow: the
FreeSWITCH `mod_audio_fork` WebSocket only — which is the correct primary
transport for a FusionPBX/FreeSWITCH product.

Verdict: **skip unless multi-PBX support is required**; ARI/AudioSocket/
ExternalMedia are Asterisk-side transports. Each would cost **M–L** and adds a
support surface the product does not target.

### 4. Realtime voice providers

Upstream: Deepgram (2,403), OpenAI Realtime (3,514), Google Live/Vertex
(3,287), ElevenLabs agent (934), xAI Grok (3,404). Convi-Flow: none — modular
STT/LLM/TTS only.

Value: lower latency than a half-duplex pipeline; required for a truly
conversational agent. Cost: each **L–XL**, and Convi-Flow would implement them
as provider adapters on its own loop (upstream code is welded to the
monolithic engine). Recommendation: **after barge-in**, and only for providers
the owner actually uses.

### 5. Modular pipelines / provider breadth

Upstream: orchestrator (2,550) + azure (1,218), deepgram (878), deepgram_flux
(590), fish_audio (759), google (779), groq (566), ollama (535), local (1,442),
openai (1,358). Convi-Flow: VoiceStudio STT/TTS + any OpenAI-compatible chat
endpoint (config-swapped, no per-provider code).

Recommendation: **do not port the orchestrator wholesale.** Add thin adapters
(S–M each) for specific STT/TTS providers on demand; the OpenAI-compatible LLM
path already covers most chat backends. A provider catalog/registry (**M**)
only becomes useful when more than two providers exist.

### 6. Telephony tools

Upstream: extension-status check (1,026), attended transfer (907),
unified transfer (831), voicemail resources, transcript request (542), tool
registry (849), execution history (588), runtime config (585). Convi-Flow:
hangup via ESL only.

Value: **high** — these are the in-call actions a phone agent actually needs
("transfer me to a human", "check if the desk is available"). Convi-Flow
equivalents map to FreeSWITCH ESL commands (`uuid_transfer`, `uuid_broadcast`,
voicemail interaction). Effort: **M each**, plus a tool registry (**M**) once
there are two or more tools. Required before the upstream Tools/Agents UI
pages can return.

### 7. Business integrations

Upstream: Microsoft calendar (1,919), Google calendar (1,708), Calendly,
Pushover, email, HTTP lookup/webhook/in-call summaries (~2,000), MCP client +
example servers, A2A delegation. Convi-Flow: none.

Value: appointment booking and notifications are common agent jobs. Effort:
**S–M each**; MCP **M**. These are independent — pick per actual use case. No
UI dependency (they surface as tools, area 6).

### 8. Local AI server

Upstream: `local_ai_server/`, GPU compose variant, Ollama setup. Convi-Flow:
VoiceStudio already runs locally on the target host (CPU-only; ~72× realtime
throughput constraint documented in the deployment runbook).

Verdict: **skip.** The constraint on the target is inference hardware, not
missing software; a second local server does not change that.

### 9. Go CLI

Upstream: `cli/` — troubleshoot, validator, dialplan, build policy, config,
health, configmerge, demo, wizard. Convi-Flow: `scripts/validate_conviflow.py`
plus documented procedures.

Verdict: **defer (L–XL).** Python equivalents of the genuinely useful pieces
(health check, dialplan review) can be added as scripts at **S–M each** if
needed.

### 10. Self-updater

Upstream: `updater/run.sh` (1,045 LOC) + rebuild-jobs API. Convi-Flow:
`git pull` + compose rebuild is the documented update path.

Verdict: **defer (M–L).** Worth porting only after the Admin UI makes
one-click updates valuable.

### 11. Outbound calling and VICIdial

Upstream: outbound store (1,858), VICIdial store (1,492) + integration,
campaign APIs (1,099 + 959), consent/voicemail prompt assets, call-scheduling
page. Marked **alpha** upstream.

Verdict: **defer (XL combined).** FusionPBX/FreeSWITCH has its own dialing
paths; compliance-sensitive outbound needs its own approved design. Revisit
only on explicit demand; the CallScheduling UI page depends on it.

### 12. Domain and misc modules

- `src/aviation/` (ATIS-specific): **skip** — narrow domain feature.
- Ops scripts (40+: log analysis, SQLite backup, call capture, monitoring,
  provider smoke tests): port selectively at **S each** when the matching need
  appears (e.g., SQLite backup after call history lands).
- Docs suite (60+ upstream guides): not portable as-is; Convi-Flow docs grow
  with each feature above.
- Install/preflight system (84 KB + 139 KB scripts, 13 compose variants):
  **defer (L)** — the single-container install is intentionally simpler.

## Already covered adequately

Convi-Flow already has, with tests and deployment evidence: fail-closed startup
(`audio_fork_available` gate), loopback-only defaults, env-var-name-only
secrets, bounded waits/timeouts, call-scoped cleanup via ESL, provider HTTP
with retries, an authenticated public WSS route (verified origin and edge),
focused test suite, CI, and the repository validator.

Deliberately not taken from upstream under any option: inherited product
branding or imagery, the unlicensed media-module fork, and unreviewed
Docker-socket authority.

## Suggested sequence

1. **Convi-Flow service APIs** (status, sessions, logs, config apply) — M.
2. **Admin UI v1** (shell, login, dashboard, config editor, logs) — L.
3. **No-input watchdog**, then **call history** (+ CallHistory page) — S–M, M–L.
4. **Telephony tools** (transfer, extension status, voicemail) + tool
   registry, then Tools/Agents pages — M each.
5. **Barge-in / streaming playback**, then realtime providers as chosen — L–XL.
6. Business integrations and remaining areas strictly on demand.

Items 1–2 fulfill the owner's chosen outcome; 3–6 are the menu to pick from.
