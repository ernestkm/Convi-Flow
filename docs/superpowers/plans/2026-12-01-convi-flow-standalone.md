# Convi-Flow Standalone System Implementation Plan

**Developed By Ernest Manamela**

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a clean Convi-Flow-only repository and complete every authorized deployment stage that can be executed and verified on the actual host.

**Architecture:** Remove the inherited application from the current branch while preserving Git history and four legal/history files. Build one standalone Convi-Flow Python service with Convi-Flow-only instructions and Ernest Manamela credit everywhere, then deploy through a pinned MIT-licensed FreeSWITCH media module behind a reversible test route and authenticated TLS proxy.

**Tech Stack:** Python 3.11 stdlib + PyYAML, FreeSWITCH 1.11.4/FusionPBX, MIT-licensed `mindigest/mod_audio_fork`, VoiceStudio OpenAI-compatible STT/TTS, OpenAI-compatible chat LLM, Docker Compose, nginx, GitHub MCP.

**Spec:** `docs/superpowers/specs/2026-11-30-convi-flow-standalone-design.md`

## Global Constraints

- Product identity is only `Convi-Flow`; every retained text file contains `Developed By Ernest Manamela`.
- Legacy branding may remain only in `LICENSE`, `NOTICE.md`, `CONTRIBUTORS.md`, `CHANGELOG.md`, and Git history.
- Never print, commit, or expose secret values, caller audio/PII, or private raw evidence.
- Do not use the previously reviewed unlicensed candidate module; its pinned revision has no license file.
- Use a pinned, license-verified module revision and preserve its license/SBOM evidence.
- Back up every live file before replacement and define restoration before each live stage.
- Report DNS/provider/access blockers exactly; never simulate successful deployment or calls.

## Review Focus

- Accidental deletion of standalone assets: create and review the retention allowlist before `git rm`.
- Missing credit in extensionless/JSON/binary files: run the mechanical tracked-file branding validator.
- Legacy instructions hidden in inherited CI/examples: scan tracked content outside the four exceptions.
- Media command/protocol drift: compare the pinned module source and run its protocol smoke tests before calls.
- Shutdown or public-route failure after deployment: test SIGTERM/restart and nginx rollback without exposing an unauthenticated listener.

---

### Task 1: Standalone cleanup, branding, and replacement CI

**Files:**
- Retain: `conviflow/`, `tests/conviflow/`, `config/convi-flow.example.yaml`, `deploy/`, `docs/CONVI_FLOW/`, `docs/superpowers/`, legal/history files, and Git metadata.
- Replace: `README.md`, `AGENTS.md`, `.env.example`, `.dockerignore`, `.gitignore`, `Dockerfile`, `docker-compose.yml`, `requirements.txt`, `Makefile`, `main.py`, `NOTICE.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `GOVERNANCE.md`.
- Create: `.github/workflows/conviflow-ci.yml`, `scripts/validate_conviflow.py`.
- Remove: inherited application trees, legacy Compose variants, legacy tests/docs/examples/CI, inherited assistant-context files, inherited product images, and obsolete Convi-Flow-suffixed Docker files.

**Interfaces:**
- Produces: a clean tracked-file set and `python3 scripts/validate_conviflow.py` for branding, secret-marker, and local-link checks.

- [ ] **Step 1: Record baseline and retention allowlist**
  Run `git status --short`, `git log -1 --oneline`, and list every retained path before deletion. Include the design/spec/plan and four legal/history exceptions.

- [ ] **Step 2: Write the failing repository validator**
  Require exact `Developed By Ernest Manamela` in every tracked text file, `developed_by` in JSON, and no inherited product branding or legacy repository identifiers outside the four exceptions. Run it and confirm the inherited tree fails.

- [ ] **Step 3: Apply the reviewed cleanup and replacements**
  Use `git rm` only for paths outside the allowlist. Rename canonical Docker/Compose files. Add Ernest credit to every retained file without altering the MIT grant.

- [ ] **Step 4: Verify the clean repository**
  Run `python3 scripts/validate_conviflow.py`, the 60-test Convi-Flow suite, syntax compilation, config/Compose checks, and `git diff --check`. Expected: all pass; no legacy branding outside exceptions.

- [ ] **Step 5: Commit**
  `feat(conviflow): create standalone Ernest Manamela product`

### Task 2: Convi-Flow instructions and GitHub metadata

**Files:** `README.md`, `docs/CONVI_FLOW/*.md`, `NOTICE.md`, `.github/`, and GitHub repository metadata.

**Interfaces:**
- Produces: Convi-Flow-only installation, configuration, deployment, rollback, and validation instructions.

- [ ] **Step 1: Replace inherited instructions**
  Document only actual Convi-Flow behavior, secret provisioning, local verification, deployment stages, rollback, and unresolved external prerequisites. Update the stale notice statement about retained legacy sources.

- [ ] **Step 2: Validate documentation**
  Run the validator and local Markdown link checker. Expected: no legacy product instructions or broken local links.

- [ ] **Step 3: Update GitHub**
  Set description to `Convi-Flow — Developed By Ernest Manamela. Standalone FusionPBX/FreeSWITCH voice-agent platform.`, homepage to `https://github.com/ernestkm/Convi-Flow`, and Convi-Flow topics. Read back and verify the public values.

- [ ] **Step 4: Commit**
  `docs(conviflow): publish Ernest Manamela product guidance`

### Task 3: License-verified media module build

**Files:** private build/evidence outside Git; sanitized `docs/CONVI_FLOW/MEDIA_MODULE.md` in Git.

**Interfaces:**
- Produces: pinned `mod_audio_fork.so`, license/source revision evidence, and protocol/build smoke results.

- [ ] **Step 1: Pin and inspect `mindigest/mod_audio_fork`**
  Record the exact current commit, verify `LICENSE` and extended `uuid_audio_fork` arguments in that revision, and check FreeSWITCH 1.11.4 build requirements.

- [ ] **Step 2: Install only approved build prerequisites**
  Back up package state where practical. Install missing compiler/CMake/FreeSWITCH header/libwebsockets/Speex/Boost dependencies through the host package manager; do not change call routing.

- [ ] **Step 3: Build and test without loading**
  Run upstream build/tests and Convi-Flow protocol smoke checks. Preserve source revision, license, dependency versions, and SBOM/build log in private evidence.

- [ ] **Step 4: Commit sanitized evidence**
  `build(conviflow): document licensed media module validation`

### Task 4: Reversible runtime installation

**Files:** private host backups and systemd/FreeSWITCH configuration; sanitized deployment docs in Git.

**Interfaces:**
- Consumes: Task 3 module artifact and existing host secret stores.
- Produces: running loopback Convi-Flow service and loaded media module with rollback evidence.

- [ ] **Step 1: Back up and stage**
  Snapshot active module lists, dialplan, nginx configuration, service files, and current Convi-Flow files into a timestamped private backup.

- [ ] **Step 2: Install module and service**
  Install the validated `.so`, add a reviewed module-load entry, install Convi-Flow from the clean commit, and provision only required environment variables without printing values.

- [ ] **Step 3: Validate startup**
  Run module/API inspection and Convi-Flow config checks before enabling media. Then set the local runtime `audio_fork_available: true`, start the service, and verify loopback listener and logs without secrets.

- [ ] **Step 4: Verify shutdown and rollback readiness**
  SIGTERM the service, confirm bounded exit and port cleanup, restart it, and demonstrate that the backup restores the previous configuration if acceptance fails.

### Task 5: Controlled FusionPBX call qualification

**Files:** private test dialplan and sanitized call-validation report.

**Interfaces:**
- Produces: controlled call evidence for media, providers, cleanup, and concurrency.

- [ ] **Step 1: Install a test-only route**
  Use real `${uuid}` metadata, mono/mixed 16 kHz audio, and a writer such as `silence_stream` where required by the module. Keep the route out of production destinations.

- [ ] **Step 2: Verify conversations and failures**
  Exercise STT -> LLM -> TTS, two-way binary and JSON audio, Basic Auth when enabled, invalid auth, provider timeout, hangup markers, and final-word audibility.

- [ ] **Step 3: Verify lifecycle**
  Exercise concurrent calls, caller hangup, assistant hangup, SIGTERM during provider/media activity, and restart recovery. Confirm no parked channels or leaked sockets remain.

- [ ] **Step 4: Remove or disable the test route**
  Preserve sanitized evidence and restore normal routing unless the user separately approves a production destination.

### Task 6: DNS, certificate, and authenticated public WSS

**Files:** private DNS/certificate/nginx state and sanitized public-route report.

**Interfaces:**
- Produces: verified `wss://convi-flow.hostedservices.cloud/audio` or an exact external blocker.

- [ ] **Step 1: Establish DNS access**
  If authorized DNS-provider access exists, create the A record for the approved host and verify propagation. Otherwise stop this task and report that repository/local deployment can still proceed.

- [ ] **Step 2: Issue and install the certificate**
  Use the existing approved certificate workflow, restrict key permissions, and verify the exact hostname and expiry without printing key material.

- [ ] **Step 3: Enable the reviewed nginx proxy**
  Install the Convi-Flow `/audio` virtual host with WebSocket headers and no unrelated routes. Run `nginx -t`; reload only on success and retain the prior configuration for immediate restoration.

- [ ] **Step 4: Verify authenticated public media**
  Confirm valid and invalid Basic Auth behavior, TLS verification, WSS two-way audio, and `/` returning 404. Roll back on failure.

### Task 7: Final review and publication

**Files:** sanitized final evidence and Git history.

- [ ] **Step 1: Run final local gates**
  Run the validator, all retained tests, config/Compose checks, secret/link/branding scans, and `git diff --check`.

- [ ] **Step 2: Obtain an independent code/deployment review**
  Resolve concrete correctness/security findings and distinguish executed validation from external blockers.

- [ ] **Step 3: Push and verify GitHub**
  Push reviewed commits to `origin/main`; verify remote SHA, clean tree, description, homepage, topics, and public README branding.
