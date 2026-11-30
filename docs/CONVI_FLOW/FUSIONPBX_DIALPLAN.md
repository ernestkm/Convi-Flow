# FusionPBX and FreeSWITCH dialplan guidance

> **File-only example.** The XML below is illustrative and has not been
> live-qualified. Do not install it, replace the placeholder extension, enable
> audio forking, or run a FreeSWITCH reload until the complete change has been
> explicitly approved and validated.

## Connection contracts

- Convi-Flow uses FreeSWITCH ESL at `127.0.0.1:8021` for call control. Keep ESL
  bound to loopback, retain the existing ACL, and supply its secret only through
  the environment variable named by `FREESWITCH_ESL_PASSWORD`.
- The media WebSocket listener is `127.0.0.1:8091` with `media_path: /audio`.
  The dialplan URL, Convi-Flow YAML, and any reverse proxy must use the same path.
- Only `mono` or `mixed` is accepted until stereo deinterleaving exists; these
  examples use `mixed`.
- Server-to-module JSON uses `type`: `playAudio` carries `audioContent`, and the
  other control types are `killAudio`, `mark`, and `clearMarks`.
- VoiceStudio STT/TTS uses `http://127.0.0.1:3900/v1`; the separate
  OpenAI-compatible chat LLM is configured elsewhere. VoiceStudio has no
  `/v1/chat/completions` route.

The intended local media command is:

```text
uuid_audio_fork <uuid> start ws://127.0.0.1:8091/audio mixed 16000 conviflow {"callUuid":"<uuid>"} true true 16000
```

The initial metadata must carry the actual channel UUID in `callUuid` so cleanup
can target the correct call. When an approved TLS endpoint is enabled, use
`wss://` and its public `/audio` URL instead of loopback `ws://`.

## Module approval gate

`audio_fork_available` defaults to `false`, and `ConviFlowService` refuses to
start while it is `false`. Keep this fail-closed behavior until a validated
`mod_audio_fork` is installed, loaded, and deliberately enabled in the local
Convi-Flow configuration. Setting the flag does not install a module.

Observed FreeSWITCH is `1.11.4`. The source reference under discussion is
`W1ck3dZA/mod_audio_fork` at commit
`0e10fb5663185e283ad5018dc06f7b0447d64a14`, but no license was found. **Do not
vendor that source.** The pin is not a compatibility or redistribution approval.
Any build, installation, or load requires explicit approval followed by
validation against the actual FreeSWITCH installation.

## Example XML — do not apply

The non-routable expression `^REPLACE_WITH_APPROVED_EXTENSION$` is intentional.
Review the tenant context, destination ownership, answer behavior, and call
cleanup before choosing any real extension or replacing the example `park`
action. `api_on_answer` defers the fork command until answer. `${uuid}` is the
FreeSWITCH channel UUID, and the XML-escaped metadata expands it into `callUuid`
for call-specific cleanup.

Optional Basic Auth requires the pinned module's channel variables
`MOD_AUDIO_BASIC_AUTH_USERNAME` and `MOD_AUDIO_BASIC_AUTH_PASSWORD` to match the
values resolved by Convi-Flow from `CONVIFLOW_MEDIA_USER` and
`CONVIFLOW_MEDIA_PASSWORD`. Provision them through a separately approved secret
mechanism outside the repository. Missing or mismatched values fail with `401`.
The commented actions illustrate protected deployment-variable references only;
never put secret values in docs, YAML, or XML.

```xml
<include>
  <!-- Replace "default" only after reviewing the approved FusionPBX context. -->
  <context name="default">
    <extension name="convi-flow-example-do-not-install">
      <condition field="destination_number" expression="^REPLACE_WITH_APPROVED_EXTENSION$">
        <!-- Optional Basic Auth: uncomment only after approved secret provisioning.
        <action application="set" data="MOD_AUDIO_BASIC_AUTH_USERNAME=${conviflow_media_username}"/>
        <action application="set" data="MOD_AUDIO_BASIC_AUTH_PASSWORD=${conviflow_media_password}"/>
        -->
        <action application="set" data="api_on_answer=uuid_audio_fork ${uuid} start ws://127.0.0.1:8091/audio mixed 16000 conviflow {&quot;callUuid&quot;:&quot;${uuid}&quot;} true true 16000"/>
        <action application="answer"/>
        <action application="park"/>
      </condition>
    </extension>
  </context>
</include>
```

For an approved TLS deployment, the command inside `api_on_answer` would instead
use this shape:

```text
uuid_audio_fork <uuid> start wss://convi-flow.hostedservices.cloud/audio mixed 16000 conviflow {"callUuid":"<uuid>"} true true 16000
```

That hostname is planned but currently unresolved; the TLS example is not an
availability claim. See [the commented nginx example](../../deploy/nginx/convi-flow.conf)
for its separate DNS, certificate, and approval prerequisites.

## Safe review steps

1. Keep the snippet in documentation or another location outside FreeSWITCH's
   active dialplan include directories. Compare it with the actual FusionPBX
   tenant/context and existing routes.
2. Confirm the approved extension, call ownership, loopback ESL restrictions,
   `/audio` listener, VoiceStudio routes, separate LLM configuration, and
   rollback plan. YAML must contain only environment variable names, not secrets.
3. Check XML syntax offline if useful, for example with
   `xmllint --noout reviewed-convi-flow.xml`. Syntax validation alone does not
   qualify routing or media.
4. Verify that the exact module build was approved and validated on FreeSWITCH
   `1.11.4`; only then propose the separate `audio_fork_available: true` change.
5. Obtain explicit approval before copying XML into an active FusionPBX location,
   enabling the flag, issuing `reloadxml`, or placing a test call. Use the normal
   reviewed change process for any later reload; no live reload is part of this
   document.
