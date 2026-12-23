# FusionPBX and FreeSWITCH dialplan guidance

**Developed By Ernest Manamela**

> **Example with limited target evidence.** Controlled checks supported the real
> UUID metadata, mixed 16 kHz media, and endless-writer behavior below. On
> 2026-12-22 a reversible `convi-test` route was installed on the host and the
> media path was observed: `uuid_audio_fork` started on answer, Convi-Flow
> accepted the WebSocket, and binary L16 audio frames reached it. A full
> STT -> LLM -> TTS conversation and production route were not qualified
> (CPU-only TTS latency). Do not install this example, replace the placeholder
> extension, enable audio forking, or run a FreeSWITCH reload until the complete
> change has been explicitly approved and validated.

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

The media URL may carry `?agent=<slug>` (for example
`ws://127.0.0.1:8091/audio?agent=sales`) to select an Agent stored in
`operator.agents_db`. The path before the query must still equal
`freeswitch.media_path`. A malformed or unknown selector falls back to
`operator.default_agent_slug` with a logged warning; a disabled Agent is
ignored and the call uses conversation defaults.

## Module approval gate

`audio_fork_available` defaults to `false`, and `ConviFlowService` refuses to
start while it is `false`. Keep this fail-closed behavior until a validated
`mod_audio_fork` is installed, loaded, and deliberately enabled in the local
Convi-Flow configuration. Setting the flag does not install a module.

Observed FreeSWITCH is `1.11.4`. No media-module source or binary is vendored.
The reviewed source is `mindigest/mod_audio_fork`
`0.3.0` at commit `52c842e944e1b3dbc6bdba328b5d74e173e613db` (MIT). **Do not
vendor the module.** The earlier `mod_audio_fork` fork pin (`0e10fb56...`) is not used
because no license was found. A pin is not a compatibility or redistribution
approval. Preserve build, license, and protocol evidence. Any build,
installation, or load requires explicit approval followed by validation against
the actual FreeSWITCH installation.

## Example XML — do not apply

The non-routable expression `^REPLACE_WITH_APPROVED_EXTENSION$` is intentional.
Review the tenant context, destination ownership, answer behavior, and call
cleanup before choosing any real extension or replacing the example writer.
`api_on_answer` defers the fork command until answer. `${uuid}` is the
FreeSWITCH channel UUID, and the XML-escaped metadata expands it into `callUuid`
for call-specific cleanup. The pinned module raises `CF_BREAK` for `killAudio`;
an ordinary `playback(silence_stream://...)` writer then returns and can fall
through to an unintended hangup. Controlled checks used `endless_playback` to
keep a writer available across that control message.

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
        <action application="endless_playback" data="silence_stream://3600000,0"/>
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

That hostname resolves and the reviewed nginx vhost is installed, but
authenticated WSS media has not been end-to-end validated. See the
[nginx example](../../deploy/nginx/convi-flow.conf) for its DNS, certificate,
and approval prerequisites.

## Safe review steps

1. Keep the snippet in documentation or another location outside FreeSWITCH's
   active dialplan include directories. Compare it with the actual FusionPBX
   tenant/context and existing routes. Where the FusionPBX Lua XML handler binds
   `dialplan`, a static include alone is not the served route: install the
   reviewed route through FusionPBX's dialplan store and invalidate only that
   controlled context's cache. Remove that route and its cache entry after the
   controlled test.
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
