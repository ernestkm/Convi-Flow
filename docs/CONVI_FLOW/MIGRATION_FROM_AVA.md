# Migration from AVA to Convi-Flow

## Status and provenance

Convi-Flow is a public adaptation of
[`hkjarral/AVA-AI-Voice-Agent-for-Asterisk` v7.7.5](https://github.com/hkjarral/AVA-AI-Voice-Agent-for-Asterisk/tree/v7.7.5)
for FusionPBX/FreeSWITCH. The upstream project is MIT-licensed. Preserve its
copyright and permission notices, contributor attribution, changelog, and source
history; the root [LICENSE](../../LICENSE) remains applicable.

The new `conviflow` Python package is an adaptation slice, not an upstream AVA
release or a drop-in replacement for the Asterisk engine. **It is not
live-qualified. This document makes no deployment, production-readiness, or
successful-call claims.** Existing Asterisk/FreePBX documentation remains in the
repository for historical reference; its procedures are not Convi-Flow setup
instructions.

## Stable upstream identifiers

Do not rename established runtime contracts as part of this adaptation. In
particular, preserve existing uses of:

- `AAVA_*` and `ASTERISK_*` environment variables;
- `asterisk-ai-voice-agent`, Stasis application names, and `app_name`;
- `COMPOSE_PROJECT_NAME` and `/mnt/asterisk_media`;
- existing image and container names.

The `conviflow` package and Convi-Flow-specific configuration coexist with these
identifiers; they do not authorize a wholesale rename of the upstream runtime.

## Target architecture

| Component | Contract |
| --- | --- |
| Call control | FreeSWITCH ESL on `127.0.0.1:8021`; keep it loopback-only and protected by the existing ACL and `FREESWITCH_ESL_PASSWORD` environment value. |
| Media | `mod_audio_fork` connects to Convi-Flow on `127.0.0.1:8091` at `/audio`, using mixed 16 kHz audio. Use `wss://` when TLS is enabled. |
| Speech | VoiceStudio on the same server at `http://127.0.0.1:3900/v1`, with `/audio/transcriptions` for STT and `/audio/speech` for TTS. |
| Conversation model | A separate OpenAI-compatible chat provider configured by `llm.base_url` and its own credential. VoiceStudio does **not** provide `/v1/chat/completions`. |

See [FusionPBX dialplan guidance](FUSIONPBX_DIALPLAN.md) for the media command
and its approval gate.

## Configuration boundary

Start from `config/convi-flow.example.yaml` and review a local configuration
without copying secrets into it. YAML contains environment **variable names**,
never their values:

```yaml
freeswitch:
  esl_password_env: FREESWITCH_ESL_PASSWORD
  media_path: /audio
  audio_fork_available: false
  # Optional Basic Auth variable names; values stay outside YAML.
  # media_basic_auth_user_env: CONVIFLOW_MEDIA_USER
  # media_basic_auth_password_env: CONVIFLOW_MEDIA_PASSWORD

voicestudio:
  base_url: http://127.0.0.1:3900/v1
  api_key_env: VOICESTUDIO_API_KEY

llm:
  # Set this independently of VoiceStudio.
  api_key_env: CONVIFLOW_LLM_API_KEY
```

`audio_fork_available` defaults to `false`, and `ConviFlowService` refuses to
start while it is `false`. Preserve this fail-closed behavior until a validated
module is installed and explicitly enabled. Only `mono` or `mixed` is accepted
until stereo deinterleaving exists; examples remain `mixed`. Initial media
metadata must contain `callUuid` with the actual channel UUID so cleanup targets
the correct call.

Optional Basic Auth requires the module channel variables
`MOD_AUDIO_BASIC_AUTH_USERNAME` and `MOD_AUDIO_BASIC_AUTH_PASSWORD` to match the
values Convi-Flow resolves from `CONVIFLOW_MEDIA_USER` and
`CONVIFLOW_MEDIA_PASSWORD`. Provision those values through a separately approved
secret mechanism outside the repository; missing or mismatched values fail with
`401`. Never place secret values in docs, YAML, or XML.

No module is vendored from `W1ck3dZA/mod_audio_fork`, because no license was
found. The documented source reference is commit
`0e10fb5663185e283ad5018dc06f7b0447d64a14`; observed FreeSWITCH is version
`1.11.4`. Neither fact establishes compatibility or grants redistribution rights.
Any build, installation, or module load requires separate explicit approval and
validation.

## Review sequence

1. Preserve the upstream checkout, history, notices, operator data, and existing
   runtime identifiers. Record a rollback baseline before any future change.
2. Review the Convi-Flow YAML and environment-name references. Keep VoiceStudio
   STT/TTS separate from the chat LLM and keep credentials out of YAML and docs.
3. Leave the example dialplan and nginx configuration unapplied. Review
   [the nginx example](../../deploy/nginx/convi-flow.conf) only after planning
   DNS, certificate, access-control, and rollback changes.
4. Obtain explicit approval before building/installing `mod_audio_fork`, changing
   `audio_fork_available`, installing dialplan or nginx configuration, or
   reloading any service.
5. Qualify the actual target before making deployment claims: verify module and
   FreeSWITCH compatibility, ESL authorization, WebSocket framing and `/audio`
   routing, STT/LLM/TTS behavior, two-way audio, failure and timeout handling,
   hangup cleanup, and restart recovery with controlled test calls.

## Migration limitations

- There is no automated ARI/Stasis-to-FreeSWITCH or Asterisk dialplan migration.
- Existing Asterisk transports, providers, Admin UI behavior, telephony tools,
  and call flows are not qualified for Convi-Flow by this slice.
- This slice does not define migration of Agents, call history, DNC/consent,
  callbacks, dispositions, transfer policy, credentials, or other operator state.
  Review each separately and fail closed rather than inferring ownership.
- `convi-flow.hostedservices.cloud` is planned but currently unresolved. DNS,
  certificate issuance, public reachability, and TLS media have not been
  validated.
- No files in this documentation slice install software, change live routing,
  enable audio forking, or reload FreeSWITCH/nginx.
