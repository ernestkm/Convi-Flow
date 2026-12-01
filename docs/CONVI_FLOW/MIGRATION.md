# Convi-Flow migration boundaries

**Developed By Ernest Manamela**

## Current branch

Convi-Flow is a standalone FusionPBX/FreeSWITCH adaptation distributed under the
MIT license. The original copyright, contributor attribution, release history,
and source history remain preserved in [`LICENSE`](../../LICENSE),
[`NOTICE.md`](../../NOTICE.md), [`CONTRIBUTORS.md`](../../CONTRIBUTORS.md),
[`CHANGELOG.md`](../../CHANGELOG.md), and Git objects.

The current branch intentionally contains no inherited application runtime,
operator UI, provider catalog, images, or setup instructions. Historical material
is available through Git history and is not current product guidance.

## No automated state migration

This slice does not migrate Agents, call history, consent or suppression lists,
callbacks, dispositions, transfer policy, credentials, or other operator state.
Review every data class separately and fail closed rather than inferring ownership
or compatibility. No existing dialplan is converted automatically.

## Configuration boundary

Start from `config/convi-flow.example.yaml` and copy it to an ignored local file.
YAML contains environment variable names, never their values. VoiceStudio STT/TTS
and the separate OpenAI-compatible chat LLM require independent endpoint and
credential review.

Keep `audio_fork_available: false` until the exact media module is pinned,
license-verified, installed, and validated. Setting the flag does not install a
module. Only `mono` and `mixed` audio are accepted; initial media metadata must
contain the actual channel UUID in `callUuid` for call-specific cleanup.

See [FusionPBX dialplan guidance](FUSIONPBX_DIALPLAN.md) for protocol and approval
requirements.

## Review sequence

1. Preserve source history, notices, operator data, and existing routes. Record a
   rollback baseline before any host change.
2. Review non-secret YAML and provision required values through the approved local
   secret mechanism.
3. Leave the example dialplan and nginx configuration unapplied until DNS,
   certificate, access-control, media, and rollback reviews are complete.
4. Qualify the actual target: module compatibility, ESL authorization, WebSocket
   framing, STT/LLM/TTS, two-way audio, timeout handling, hangup cleanup,
   concurrent calls, and restart recovery.
5. Record which checks were executed and which external prerequisites remain.
   Automated tests alone do not establish migration or production readiness.

Use the [deployment and rollback runbook](DEPLOYMENT.md) for secret provisioning,
local verification, staged runtime and public-route review, restoration order,
and evidence boundaries. No live migration or rollback action is authorized by
these documents.
