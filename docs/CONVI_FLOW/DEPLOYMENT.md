# Convi-Flow deployment and rollback

**Developed By Ernest Manamela**

> **Source-only runbook.** Nothing in this document authorizes a live change.
> Obtain explicit approval before installing a module or route, starting or
> reloading a service, changing DNS or certificates, exposing public media, or
> placing a call. The repository examples perform none of those actions.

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

## Evidence boundary

Report exact commands, source revision, target revision, and observed results.
Distinguish automated source checks from target-host, public-route, and call
checks. Missing DNS access, provider entitlement, module validation, or host
access is an external blocker to report, not something to simulate.
