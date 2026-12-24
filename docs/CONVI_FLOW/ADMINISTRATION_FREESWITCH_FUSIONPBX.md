# FreeSWITCH and FusionPBX administration for Convi-Flow

**Developed By Ernest Manamela**

> **File-only operator guide.** This document describes review and administration
> procedures only. It does not install, configure, reload, or place a call, and no
> procedure in it has been live-qualified. Convi-Flow is fail-closed and
> `mod_audio_fork` is not approved by default. Do not apply any step to a live
> system without a separate reviewed change approval and a tested rollback plan.

## Scope and status

This guide is the operator-facing companion to
[Migration to Convi-Flow](MIGRATION.md) and
[FusionPBX and FreeSWITCH dialplan guidance](FUSIONPBX_DIALPLAN.md). It assumes
FreeSWITCH and FusionPBX are already installed and that ordinary
extension-to-extension calls work. It covers only the Convi-Flow slice in this
repository:

- the `conviflow/` Python package and its tests;
- [the example configuration](../../config/convi-flow.example.yaml);
- [the commented nginx example](../../deploy/nginx/convi-flow.conf).

It does **not** cover the inherited engine (`src/`, `admin_ui/`, `cli/`,
`local_ai_server/`, `updater/`), which remains in this tree for attribution and
historical context. Inherited upstream documentation describes legacy PBX
platforms, not this FreeSWITCH integration.

**How claims are labelled in this guide:**

- **Documented** means stated by this repository's Convi-Flow docs or example
  configuration.
- **Observed** means read from the host this guide was prepared for. It is
  evidence of the current install, not a guarantee, and must be confirmed again
  before a change.
- **Qualified** means proven on the target with controlled tests. This document
  qualifies nothing.

**Host baseline used while writing.** Every row must be confirmed on the running
system before it is relied on.

| Item | Documented or observed | Confirm with |
| --- | --- | --- |
| FreeSWITCH | 1.11.4 (repository documentation) | `fs_cli -x "version"` |
| FreeSWITCH run user | `www-data` on this host | `ps -o user,pid,args -C freeswitch` and the service unit |
| ESL endpoint | `127.0.0.1:8021` | `ss -ltnp '( sport = :8021 )'` |
| FusionPBX install | `/var/www/fusionpbx` | nginx vhost and the GUI |
| FusionPBX web host | `hpbx01.hostedservices.cloud` | nginx vhost; use your actual hostname |
| FusionPBX version | 5.5.x (checkout reported `5.5.7-1089-g9164c2f7b`) | GUI dashboard or `git -C /var/www/fusionpbx describe --tags` |
| VoiceStudio | `http://127.0.0.1:3900/v1` | VoiceStudio operator console or an approved health check |
| Convi-Flow media listener | `127.0.0.1:8091/audio` | service log and `ss -ltnp '( sport = :8091 )'` |

A host can run more than one FreeSWITCH instance. Before using any `fs_cli`
command, confirm you are connected to the instance that owns
`127.0.0.1:8021` and that it is the FusionPBX instance you intend to change.

## Architecture overview

Convi-Flow is a media application beside FusionPBX, not a replacement for it.
FusionPBX remains the tenant, extension, and dialplan authority. FreeSWITCH owns
each call leg. Convi-Flow receives a copy of the call audio over a WebSocket,
runs speech-to-text, a chat completion, and text-to-speech, and streams
synthesized audio back to FreeSWITCH. ESL is the call-control channel. The ESL
client in this slice can answer, play audio, start or stop a media fork, and hang
up; the current conversation flow uses it to hang up the channel when the
conversation ends.

```text
        caller / carrier / test phone
                    |  SIP + RTP
                    v
    +-------------------------------+
    | FreeSWITCH (FusionPBX owns    |
    | extensions, tenants, routes)  |
    +--------+--------------+-------+
             |              |
   ESL 8021  |              |  mod_audio_fork
 (Convi-Flow |              |  ws(s) media
  is client) |              |
             v              v
    +-------------------------------+
    | Convi-Flow                    |
    | 127.0.0.1:8091  path /audio    |
    +--------+--------------+-------+
             |              |
             v              v
      VoiceStudio      Chat LLM
   127.0.0.1:3900/v1   separate OpenAI-
     STT / TTS         compatible provider
```

### Components and ports

| Component | Endpoint | Direction | Notes |
| --- | --- | --- | --- |
| FreeSWITCH ESL | `127.0.0.1:8021/tcp` | Convi-Flow connects to FreeSWITCH | Keep loopback-only, ACL-protected, and password-protected. |
| Media fork (`mod_audio_fork`) | `127.0.0.1:8091/audio` (or `wss://.../audio`) | FreeSWITCH module connects to Convi-Flow | L16 audio in binary WebSocket frames; JSON for metadata and control. |
| VoiceStudio | `http://127.0.0.1:3900/v1` | Convi-Flow connects to VoiceStudio | `/audio/transcriptions` for STT, `/audio/speech` for TTS, `/models` for availability checks. |
| Chat LLM | `llm.base_url` | Convi-Flow connects to the provider | Must expose `/chat/completions`. VoiceStudio is not the LLM. |
| nginx | `443/tcp` (when used) | Clients connect to nginx | Terminates TLS for the optional `wss://` media vhost and serves FusionPBX. |
| Operator API and Admin UI | `127.0.0.1:8088` (default) | Browser or local client connects to the operator | JSON API plus a single-page Admin UI backed by SQLite. Keep loopback-only; see [Operator console](#operator-console-admin-ui-and-json-api). |
| `service.host` / `service.port` | `127.0.0.1:8090` in the schema | none | Parsed by the current slice but not used by the media path. Do not expose it. |
| `outbound_host` / `outbound_port` | `127.0.0.1:8040` in the schema | none | Parsed by the current slice but not used by the media path. Do not expose it. |

Source references for behavior in this guide:

| Behavior | Source |
| --- | --- |
| Startup gate and media listener | `conviflow/app.py` |
| WebSocket handshake, path, Basic Auth, TLS | `conviflow/media/websocket.py` |
| Binary/text media framing and playback | `conviflow/media/session.py` |
| ESL commands and `uuid_audio_fork` arguments | `conviflow/freeswitch/esl.py` |
| Turn-taking, hangup markers, cleanup | `conviflow/conversation.py` |
| VoiceStudio STT/TTS | `conviflow/providers/voicestudio.py` |
| Separate chat LLM | `conviflow/providers/llm.py` |
| Operator stores, API, and Admin UI | `conviflow/operator/` (`agents.py`, `providers.py`, `calls.py`, `api.py`, `ui.py`, `__main__.py`) |
| Live call recording into the operator store | `conviflow/app.py`, `conviflow/operator/calls.py` (`CallStoreRecorder`) |

### One test call in sequence

1. A test phone registers to the test extension on FreeSWITCH.
2. The caller dials the test number. FusionPBX matches the reviewed dialplan.
3. The dialplan answers and, through `api_on_answer`, runs
   `uuid_audio_fork ... start ...`.
4. `mod_audio_fork` opens a WebSocket to Convi-Flow at the configured path.
5. Convi-Flow completes the handshake, receives initial metadata containing
   `callUuid`, and starts the conversation.
6. Convi-Flow synthesizes the greeting with VoiceStudio and streams it back as
   binary L16 audio (or `playAudio` JSON when binary playback is disabled).
7. Caller audio is buffered. After the configured silence, Convi-Flow sends it
   to VoiceStudio STT, sends the transcript to the chat LLM, and synthesizes the
   reply.
8. When a hangup marker is recognized, Convi-Flow plays the goodbye, sends a
   final playback marker when binary playback is enabled, disconnects the media
   socket, and asks ESL to kill the channel.
9. If cleanup fails, the channel can remain parked. The test procedure treats
   that as a failure, not a success.

By default, the media loop is half-duplex: caller audio received while
Convi-Flow is playing a response is discarded. Optional barge-in can be enabled
with `conversation.barge_in_enabled: true`; it requires sustained speech above
the configured threshold and `barge_in_min_speech_ms`.

## Prerequisites and supported versions

### Host prerequisites

- Linux host with FreeSWITCH and FusionPBX installed and working for ordinary
  calls. On this host, FreeSWITCH runs as `www-data`.
- A `mod_audio_fork` build that was reviewed, approved, built for the exact
  FreeSWITCH version and architecture, and validated. Presence of a `.so` file
  is not validation.
- Python 3.11 and the Convi-Flow requirements (`requirements.txt`,
  currently PyYAML 6.0.2).
- VoiceStudio reachable on the same host with OpenAI-compatible speech routes.
- A separate OpenAI-compatible chat provider with a working
  `/chat/completions` route and its own credential.
- nginx and a TLS certificate only if the media WebSocket must be reached
  through a public hostname. Loopback `ws://` needs neither.
- An approved test extension, an isolated test route or DID, a change window,
  an operator who can watch logs, and a rollback owner.
- A FusionPBX administrator account with only the permissions needed for
  extensions and dialplans.

### Version and compatibility table

| Component | Documented or observed | How to confirm | Compatibility note |
| --- | --- | --- | --- |
| FreeSWITCH | 1.11.4 | `fs_cli -x "version"` | `mod_audio_fork` must match this exact build and architecture. |
| FusionPBX | 5.5.x | GUI dashboard | Menu labels, database fields, and XML handling vary by release. Confirm every GUI step on the running install. |
| Python | 3.11 | `python3 --version` | The Dockerfile pins 3.11. |
| PyYAML | 6.0.3 | `python3 -m pip show PyYAML` | Required to load the YAML config. |
| VoiceStudio | OpenAI-compatible speech API | `GET /v1/models` with an approved key | Exact version is not qualified here; model names must exist. |
| Chat LLM | OpenAI-compatible `/chat/completions` | Provider documentation | VoiceStudio does not provide this route. |
| nginx | Distribution package | `nginx -v` | Only needed for the WSS proxy or FusionPBX web service. |
| `mod_audio_fork` | `mindigest/mod_audio_fork` 0.3.0, commit `52c842e944e1b3dbc6bdba328b5d74e173e613db` | `fs_cli -x "audio_fork_version"`; recorded build manifest and checksum | MIT licensed; the source is not vendored. The pin is not an approval. |

### `mod_audio_fork` approval gate

`audio_fork_available` defaults to `false`, and `ConviFlowService` refuses to
start while it is `false`. Keep that behavior until a validated module is
installed, loaded, and deliberately enabled in the local Convi-Flow
configuration. Setting the flag does not install a module.

Before any build, install, or load:

- Obtain explicit approval for the exact module source, commit, build toolchain,
  and target FreeSWITCH version.
- Record the build provenance, module path, and SHA-256 checksum in the change
  record.
- Confirm redistribution and licensing terms separately. No module is vendored.
  The reviewed source is `mindigest/mod_audio_fork` 0.3.0 (MIT); the
  earlier `mod_audio_fork` fork pin is not used because no license was found there.
- Review the module's argument syntax, TLS verification behavior, and Basic Auth
  handling against the approved build. The command in this repository is the
  reviewed example, not an independently verified module contract.

## Convi-Flow configuration

### Configuration file

Start from [the example](../../config/convi-flow.example.yaml) and keep the
working copy outside the repository, for example
`/etc/convi-flow/convi-flow.yaml`, with restricted permissions. Never commit a
local configuration. YAML contains environment **variable names**, never their
values.

### Example YAML excerpt

```yaml
service:
  host: 127.0.0.1
  port: 8090
  log_level: INFO
  max_sessions: 32

freeswitch:
  esl_host: 127.0.0.1
  esl_port: 8021
  esl_password_env: FREESWITCH_ESL_PASSWORD
  outbound_host: 127.0.0.1
  outbound_port: 8040
  media_host: 127.0.0.1
  media_port: 8091
  media_path: /audio
  sample_rate: 16000
  mix_type: mixed
  bidirectional_audio: true
  binary_audio_stream: true
  # Fail closed until a validated mod_audio_fork build is installed and loaded.
  audio_fork_available: false
  bug_name: conviflow
  # Optional media Basic Auth: set both variable names together.
  # media_basic_auth_user_env: CONVIFLOW_MEDIA_USER
  # media_basic_auth_password_env: CONVIFLOW_MEDIA_PASSWORD
  # Optional direct TLS. Alternatively terminate TLS at nginx.
  # tls_certfile: /etc/convi-flow/tls/fullchain.pem
  # tls_keyfile: /etc/convi-flow/tls/privkey.pem

voicestudio:
  base_url: http://127.0.0.1:3900/v1
  api_key_env: VOICESTUDIO_API_KEY
  auth_mode: query
  stt_model: whisper-1
  tts_model: tts-1
  tts_voice: alloy
  tts_response_format: pcm
  tts_source_sample_rate: 24000
  language: en

llm:
  # A separate OpenAI-compatible chat provider, not VoiceStudio.
  base_url: https://api.openai.com/v1
  api_key_env: CONVIFLOW_LLM_API_KEY
  model: gpt-4o-mini

conversation:
  greeting: Hello, this is Convi-Flow. How can I help you today?
  goodbye: Goodbye.
  silence_ms: 700
  min_speech_ms: 250
  max_utterance_ms: 10000
  energy_threshold: 1800
```

### Key reference

The example file is the complete schema. This table highlights keys an operator
is likely to change. Defaults come from `conviflow/config.py`.

| Section | Key | Default | Operational note |
| --- | --- | --- | --- |
| `service` | `log_level` | `INFO` | `DEBUG` increases log volume and can expose more call detail. Use briefly. |
| `service` | `max_sessions` | `32` | Caps concurrent media connections and worker threads. |
| `service` | `host`, `port` | `127.0.0.1`, `8090` | Parsed but not used by the current media slice. Do not expose. |
| `freeswitch` | `esl_password_env` | `FREESWITCH_ESL_PASSWORD` | Name of the environment variable, not the password. |
| `freeswitch` | `media_host`, `media_port` | `127.0.0.1`, `8091` | The actual WebSocket listener. |
| `freeswitch` | `media_path` | `/audio` | Must match the module URL and any nginx `location`. |
| `freeswitch` | `sample_rate` | `16000` | Must be a multiple of 8000 and match the fork arguments. |
| `freeswitch` | `mix_type` | `mixed` | Only `mono` or `mixed`; stereo is rejected without deinterleaving. |
| `freeswitch` | `bidirectional_audio` | `true` | Passed to the ESL start helper; the dialplan example passes `true` literally. Keep both consistent. |
| `freeswitch` | `binary_audio_stream` | `true` | Controls Convi-Flow playback framing: `true` sends binary L16, `false` sends `playAudio` JSON with base64. Also passed to the ESL helper. |
| `freeswitch` | `audio_fork_available` | `false` | Startup gate. See below. |
| `freeswitch` | `bug_name` | `conviflow` | Must be a single token with no whitespace. |
| `freeswitch` | `outbound_host`, `outbound_port` | `127.0.0.1`, `8040` | Parsed but not used by the current media path. Do not expose. |
| `freeswitch` | `media_basic_auth_user_env`, `media_basic_auth_password_env` | unset | Must be set together; values come from the environment. |
| `freeswitch` | `tls_certfile`, `tls_keyfile` | unset | Must be set together for direct TLS on the media listener. |
| `voicestudio` | `base_url` | `http://127.0.0.1:3900/v1` | Must be the OpenAI-compatible speech base. |
| `voicestudio` | `auth_mode` | `query` | `query` puts the key in the URL; `bearer` sends a header. Prefer `bearer` if VoiceStudio supports it. |
| `voicestudio` | `stt_model`, `tts_model` | `whisper-1`, `tts-1` | Must exist in VoiceStudio's `/v1/models` when that list is non-empty. |
| `voicestudio` | `tts_source_sample_rate` | `24000` | Must match what VoiceStudio returns for PCM, or speech will play at the wrong speed. |
| `voicestudio` | `request_timeout_sec`, `request_attempts` | `120`, `3` | Long timeouts can occupy a media slot for the whole timeout. |
| `llm` | `base_url`, `model` | OpenAI base, `gpt-4o-mini` | Any OpenAI-compatible provider; not VoiceStudio. |
| `conversation` | `silence_ms` | `700` | Silence that ends a caller turn. |
| `conversation` | `min_speech_ms` | `250` | Minimum buffered speech before transcription. |
| `conversation` | `max_utterance_ms` | `10000` | Hard cap on one buffered utterance. |
| `conversation` | `energy_threshold` | `1800` | RMS gate. Too high loses quiet callers; too low transcribes noise. |
| `conversation` | `chunk_ms` | `320` | Parsed but not used by the current media loop. |

YAML does not rewrite the dialplan. The `uuid_audio_fork` command written in the
dialplan carries its own literal arguments (`mixed 16000 ... true true 16000`).
When the ESL helper is also used, `sample_rate`, `mix_type`,
`bidirectional_audio`, `binary_audio_stream`, and `bug_name` must agree with that
command and with Convi-Flow's audio buffering. A mismatch can produce mis-scaled
audio or wrong playback framing even though both sides appear to run.

### Fail-closed audio forking

Two independent facts matter:

1. **Convi-Flow will not start** while `audio_fork_available: false`. The exact
   error is
   `ConfigError: audio_fork_available must be explicitly enabled before starting Convi-Flow`.
   The same flag also makes the ESL `start_audio_fork` helper raise.
2. **FreeSWITCH can still run `uuid_audio_fork`** from a dialplan even when the
   Convi-Flow service is down or the flag is false. The flag is not a module
   kill switch. A dialplan that forks to a dead listener can leave the caller
   parked with no audio.

Keep the route disabled outside the approved test window. Enabling the flag is a
deliberate configuration change that requires the module approval described
above.

### Media Basic Auth

Basic Auth is optional and has two sides:

| Side | Setting | Value source |
| --- | --- | --- |
| Convi-Flow | `freeswitch.media_basic_auth_user_env` | Environment variable name, for example `CONVIFLOW_MEDIA_USER`. |
| Convi-Flow | `freeswitch.media_basic_auth_password_env` | Environment variable name, for example `CONVIFLOW_MEDIA_PASSWORD`. |
| `mod_audio_fork` | Channel variable `MOD_AUDIO_BASIC_AUTH_USERNAME` | Must equal the value Convi-Flow resolves. |
| `mod_audio_fork` | Channel variable `MOD_AUDIO_BASIC_AUTH_PASSWORD` | Must equal the value Convi-Flow resolves. |

Behavior in the current code:

- Both YAML names must be set together, or configuration validation fails.
- If the names are set but the environment values are missing, the handshake
  fails with a media protocol error.
- Missing or mismatched credentials produce `401 Unauthorized`.
- A `401` is also returned for other handshake failures, including a wrong
  WebSocket path. Do not assume it always means a bad password.

Provision the values through a separately approved secret mechanism. Never put
them in YAML, XML, the dialplan, a ticket, or shell history. If nginx also
enforces `auth_basic`, the module must send the credentials through both layers,
and the two credential stores must be deliberately kept consistent. For an
initial loopback-only test, it is usually simpler to leave Basic Auth unset on
both sides and rely on loopback binding plus firewall rules, then choose one
approved auth design before exposing the listener.

### Environment variables (names only)

| Name | Used by | Purpose | Where to set it |
| --- | --- | --- | --- |
| `FREESWITCH_ESL_PASSWORD` | Convi-Flow ESL client | Authenticate to `127.0.0.1:8021` | Protected service environment |
| `VOICESTUDIO_API_KEY` | Convi-Flow VoiceStudio client | Authenticate to STT/TTS | Protected service environment |
| `CONVIFLOW_LLM_API_KEY` | Convi-Flow LLM client | Authenticate to the separate chat provider | Protected service environment |
| `CONVIFLOW_MEDIA_USER` | Convi-Flow media listener (optional) | Basic Auth user | Protected service environment and matching module channel variable |
| `CONVIFLOW_MEDIA_PASSWORD` | Convi-Flow media listener (optional) | Basic Auth password | Protected service environment and matching module channel variable |

Use placeholders such as `__SET_BY_SECRET_MECHANISM__` in templates. Never place
a value in a YAML file, XML dialplan, unit file (`Environment=`), shell history,
chat message, or this document. systemd `EnvironmentFile=` is read by PID 1, so
the service user does not need to be able to read the file.

### Offline validation

From the repository root:

```bash
python3 -m pip install -r requirements.txt
python3 -m conviflow --check-config --config config/convi-flow.example.yaml
python3 -m conviflow --check-config --config /etc/convi-flow/convi-flow.yaml
```

`--check-config` prints a redacted summary of the configuration containing
environment variable **names**. It does not resolve secret values, contact
FreeSWITCH, VoiceStudio, or the LLM, and does not prove any endpoint is
reachable or any call will work.

## FreeSWITCH administration

### Confirm the instance and module

```bash
ps -o user,pid,args -C freeswitch
ss -ltnp '( sport = :8021 )'
fs_cli -x "version"
fs_cli -x "module_exists mod_audio_fork"
fs_cli -x "show modules" | grep -i audio_fork
```

`module_exists` returns `true` or `false`. If a module file exists, record its
provenance before using it:

```bash
sha256sum /usr/lib/freeswitch/mod/mod_audio_fork.so
```

The module directory is set by the FreeSWITCH build; `/usr/lib/freeswitch/mod`
is the Debian/Ubuntu convention. Confirm the path on the running build.

Module load and unload (`modules.conf.xml` is
`/etc/freeswitch/autoload_configs/modules.conf.xml`):

```xml
<!-- Only after the module approval gate. -->
<load module="mod_audio_fork"/>
```

```bash
# Approved change window only.
fs_cli -x "load mod_audio_fork"
fs_cli -x "unload mod_audio_fork"
```

Do not unload the module while calls are using it. Do not copy a module built
for a different FreeSWITCH version.

### ESL configuration and ACL

The ESL configuration is
`/etc/freeswitch/autoload_configs/event_socket.conf.xml` (file and directory
permissions on this host are owner-only to `www-data`). It must remain bound to
loopback:

```xml
<param name="listen-ip" value="127.0.0.1"/>
<param name="listen-port" value="8021"/>
<param name="password" value="__SET_BY_SECRET_MECHANISM__"/>
<!-- Optional, only if an approved ACL entry exists: -->
<!-- <param name="apply-inbound-acl" value="approved_acl_name"/> -->
```

Inspect it without printing the password:

```bash
sudo sed -E 's/(name="password" value=")[^"]*/\1<redacted>/' \
  /etc/freeswitch/autoload_configs/event_socket.conf.xml
```

Operational rules:

- Never bind ESL to a public address. Keep `127.0.0.1` and restrict `8021/tcp`
  with the host firewall.
- If `apply-inbound-acl` is used, define the ACL in `acl.conf.xml` and confirm
  the intended source is allowed. On the host this guide was prepared for, the
  ACL directive was commented out and loopback binding was the restriction.
- If the ESL password is still a vendor default, rotate it through the approved
  configuration process and update every client atomically. Do not print the
  old or new value.
- Connect with `fs_cli -H 127.0.0.1 -P 8021` and enter the secret at the prompt,
  or use a protected `~/.fs_cli_conf` with mode `0600`. Never pass `-p` on the
  command line; it leaks into process lists and shell history.
- After an approved change, `fs_cli -x "reloadxml"` may reload XML, but confirm
  on the running build whether `mod_event_socket` must be reloaded or
  FreeSWITCH restarted to rebind the listener.

### Dialplan snippet

The reviewed example lives in [FusionPBX and FreeSWITCH dialplan guidance](FUSIONPBX_DIALPLAN.md).
It is intentionally non-routable and must not be installed as-is:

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

Notes:

- `api_on_answer` defers the fork command until the call is answered.
- `${uuid}` is the FreeSWITCH channel UUID. The escaped JSON makes it the
  `callUuid` metadata value.
- The `${conviflow_media_username}` and `${conviflow_media_password}` names in
  the commented lines are placeholders. They must resolve from an approved
  secret mechanism; do not define them in XML.
- Argument order and meaning are defined by the approved `mod_audio_fork`
  build. Reconfirm them against that build's documentation.
- `park` keeps the channel alive while Convi-Flow owns the media. Consider a
  bounded park timeout so an abandoned channel cannot stay parked forever, and
  confirm the timeout behavior on the running install.

### Channel variables and `callUuid`

| Name | Type | Set by | Purpose |
| --- | --- | --- | --- |
| `uuid` | FreeSWITCH channel variable | FreeSWITCH | Canonical lowercase channel UUID. |
| `callUuid` | JSON metadata field | Dialplan `uuid_audio_fork` argument | Convi-Flow's cleanup target. It is not a stock FreeSWITCH channel variable. |
| `api_on_answer` | FreeSWITCH channel variable | Dialplan `set` | API command executed when the channel is answered. |
| `MOD_AUDIO_BASIC_AUTH_USERNAME` | FreeSWITCH channel variable | Approved secret provisioning | Module-side Basic Auth user, when enabled. |
| `MOD_AUDIO_BASIC_AUTH_PASSWORD` | FreeSWITCH channel variable | Approved secret provisioning | Module-side Basic Auth password, when enabled. |
| `destination_number` | FreeSWITCH channel variable | Caller / FusionPBX | Route matching. |
| `bug_name` (`conviflow`) | `uuid_audio_fork` argument | Dialplan or ESL command | Names the media bug. Must be one token. |

`callUuid` must be the actual channel UUID in canonical lowercase form.
The conversation's cleanup target is set only when the metadata value
round-trips through a UUID parser unchanged. An uppercase, braced, or malformed
value is ignored, and the call may not be hung up by Convi-Flow at the end.
Always use `${uuid}` rather than hand-typing a UUID.

### Verification commands

#### `fs_cli`

```bash
fs_cli -x "version"
fs_cli -x "module_exists mod_audio_fork"
fs_cli -x "show channels like 7XXX"
fs_cli -x "uuid_getvar <CALL_UUID> uuid"
fs_cli -x "uuid_getvar <CALL_UUID> call_uuid"
fs_cli -x "uuid_getvar <CALL_UUID> destination_number"
fs_cli -x "uuid_getvar <CALL_UUID> api_on_answer"
```

`<CALL_UUID>` and `7XXX` are placeholders. `uuid_dump <CALL_UUID>` prints every
channel variable, potentially including credentials and SIP details. Do not run
it into a shared terminal or paste its output. Prefer `uuid_getvar` for one
reviewed variable at a time.

#### XML

```bash
# Read the effective dialplan for the tenant context. Output can be large.
fs_cli -x "xml_locate dialplan context <DOMAIN_NAME>" \
  | grep -n -A 12 "convi-flow"

# Approved change window only; then re-check the effective XML.
fs_cli -x "reloadxml"
```

`xml_locate` argument order is build-dependent; confirm it with the help output
of the running FreeSWITCH. Avoid `xml_locate configuration event_socket`: it
prints the ESL password.

#### Lua

FreeSWITCH on this host uses Lua for FusionPBX's XML handler
(`/usr/share/freeswitch/scripts/app.lua xml_handler`, configured in
`lua.conf.xml`). A small read-only probe is safer than invoking application
scripts directly:

```lua
-- Example read-only probe. Review, approve, and install separately.
api = freeswitch.API()
uuid = argv[1]
if not uuid then
  freeswitch.consoleLog("err", "usage: convi-flow-probe.lua <call-uuid>\n")
  return
end
for _, name in ipairs({"uuid", "call_uuid", "destination_number", "api_on_answer"}) do
  local value = api:executeString("uuid_getvar " .. uuid .. " " .. name)
  freeswitch.consoleLog("notice", name .. "=" .. tostring(value) .. "\n")
end
```

```bash
fs_cli -x "lua /usr/local/sbin/convi-flow-probe.lua <CALL_UUID>"
```

The script path, `argv` handling, and Lua API availability differ between builds
and must be confirmed on the running install. Do not probe Basic Auth variables:
their values are secrets.

### Logs

- FreeSWITCH: `/var/log/freeswitch/freeswitch.log` (owned by `www-data` on this
  host; read with the appropriate privileges).
- Convi-Flow: standard output and standard error, collected by systemd into the
  journal when run as a service (`journalctl -u conviflow`).
- nginx: the site's `access_log` and `error_log` paths from the vhost.

Increase verbosity only for the test window, and remember that debug logs can
contain caller details. Redact before sharing.

## FusionPBX administration

FusionPBX menu labels and field names depend on the installed version, theme,
and permissions. The steps below reflect the FusionPBX 5.5.x source tree
observed on this host; **confirm each screen against the running install**.

### Test extension through the GUI

1. Sign in at `https://<FUSIONPBX_WEB_HOST>/` as an administrator with
   extension permissions. On this host the documented hostname is
   `hpbx01.hostedservices.cloud`.
2. Select the target tenant/domain if the install is multi-tenant.
3. Open **Accounts → Extensions** (labels may differ).
4. Choose **Add**.
5. Enter an unused test extension such as `7XXX`. Generate a strong registration
   password and store it in the approved password manager; never paste it into a
   ticket or this document.
6. Keep the extension in the target domain, enable voicemail only if the test
   needs it, and set a test caller ID.
7. Save, then register a test softphone to the extension.
8. Confirm registration from FreeSWITCH:
   `fs_cli -x "show registrations"` (output may include network addresses;
   redact before sharing).

### Dialplan Manager through the GUI

1. Open **Dialplan → Dialplan Manager** (in some versions the page is under an
   advanced menu).
2. Choose **Add**.
3. Fill in:
   - **Name**: `convi-flow-test` (or another clearly non-production name).
   - **Context**: the tenant domain name, not `default`, unless you are
     deliberately reviewing another context.
   - **Order**: after emergency and global routes. Confirm the actual order
     values on the install.
   - **Enabled**: only during the approved test window.
   - **Description**: `Convi-Flow test route - do not production`.
4. Add the condition:
   - **Field**: `destination_number`
   - **Expression**: `^7XXX$` (the approved test extension)
5. Add the actions. The Add form in the observed version has two action fields;
   the edit page allows more rows.
   - `set` → `api_on_answer=uuid_audio_fork ${uuid} start ws://127.0.0.1:8091/audio mixed 16000 conviflow {"callUuid":"${uuid}"} true true 16000`
   - `answer` → empty data
   - `park` → empty data
6. Save.
7. If the GUI offers the XML view (`dialplan_xml.php` stores XML in
   `v_dialplans.dialplan_xml`), inspect the generated XML read-only and confirm
   the JSON quotes were escaped correctly. Do not hand-edit production XML
   without review.

The GUI action field is split on the first colon into application and data, so
the colons inside the JSON metadata are preserved as part of the data. Verify
that in the generated XML rather than assuming it.

### Pointing a call at the Convi-Flow route

Choose one isolated path:

- **Extension-to-extension test**: register `7XXX` and dial the test number
  that the dialplan matches. This is the lowest-risk first test.
- **Inbound test DID**: create an inbound route whose destination is the test
  extension or the test dialplan. Use a dedicated DID, never a production
  number.
- **Direct dialplan entry**: temporarily point one reviewed test destination at
  the dialplan. Record the original destination and restore it afterwards.

Do not reuse a production extension, queue, ring group, or DID. The route should
be disabled outside the test window, and the park action should not be able to
trap a production channel.

### Where FusionPBX configuration lives on disk

| Item | Location on this host | Notes |
| --- | --- | --- |
| FusionPBX PHP application | `/var/www/fusionpbx` | nginx document root is `/var/www/fusionpbx/public` on this host; confirm the vhost. |
| Extensions, dialplans, settings | PostgreSQL database | The database is authoritative. GUI edits update it. Credentials live in FusionPBX's own configuration; never copy them. |
| Dialplan rendering | Lua XML handler `app.lua xml_handler` | Observed at `/usr/share/freeswitch/scripts/app.lua`, configured in `lua.conf.xml`. Confirm on the running install. |
| FreeSWITCH configuration | `/etc/freeswitch` | Owned by `www-data:www-data`; directories mode `700` on this host. |
| FreeSWITCH Lua scripts | `/usr/share/freeswitch/scripts` | Includes `app/dialplan/index.lua`. |
| FreeSWITCH logs | `/var/log/freeswitch` | `freeswitch.log`. |
| FreeSWITCH runtime | `/var/run/freeswitch` | Sockets and pid files. |
| FreeSWITCH data | `/var/lib/freeswitch` | Recordings and storage. |
| nginx configuration | `/etc/nginx/sites-enabled` | FusionPBX vhost plus any Convi-Flow media vhost. |
| TLS material | `/etc/letsencrypt/live/<hostname>` or an approved path | Private keys must stay restricted. |
| Convi-Flow configuration (recommended) | `/etc/convi-flow/convi-flow.yaml` | Environment variable names only. |
| Convi-Flow secrets (recommended) | `/etc/convi-flow/convi-flow.env` | Mode `0600`, root-owned; read by systemd. |
| Convi-Flow code (recommended) | `/opt/convi-flow` | The repository checkout may be elsewhere. |

Because FusionPBX's dialplan XML is generated by Lua from the database, do not
assume there is a per-extension XML file under `/etc/freeswitch/dialplan`. The
database is the source of truth, and `dialplan_xml.php` is a view/editor of it.

### Permissions

- On this host FreeSWITCH runs as `www-data`; many installations use a
  dedicated `freeswitch` user. Confirm before changing ownership.
- Edit `/etc/freeswitch` only with appropriate privilege, and preserve its
  existing ownership and mode. Do not `chmod 777` or make configuration
  world-readable to avoid a permission error.
- FusionPBX's web application runs under PHP-FPM. Confirm its pool user
  (commonly `www-data`). Operator dialplan changes go through the GUI/database,
  not by editing core PHP files.
- Run Convi-Flow as a dedicated non-root user, not as `www-data` or `root`.
- Keep the Convi-Flow environment file owner-only. If Convi-Flow terminates TLS
  itself, grant its service user read access to the certificate and key through
  a tight group or a protected copy; if nginx terminates TLS, Convi-Flow does
  not need the key at all.
- Keep FusionPBX administrator accounts separate from shell access to
  FreeSWITCH where possible.

## Service management

### Running Convi-Flow

For a reviewed deployment, run Convi-Flow under systemd. The offline check needs
no secret values:

```bash
python3 -m conviflow --check-config --config /etc/convi-flow/convi-flow.yaml
```

For a development-only foreground run, use a shell that already has the approved
variables exported (for example from a protected environment file). Never type
the values on the command line:

```bash
# Development host only. The shell user must already have the approved variables.
python3 -m conviflow --config /etc/convi-flow/convi-flow.yaml
```

In the systemd design below, only PID 1 reads `EnvironmentFile=`; the service
user does not need read access to the secrets file. Do not run the production
service as `root` just to read it.

Expected startup behavior when the gate is enabled and the port is free:

- the process logs `Convi-Flow media listener on 127.0.0.1:8091` (with a
  ` (TLS)` suffix when direct TLS is enabled);
- `ss -ltnp '( sport = :8091 )'` shows the listener bound to loopback;
- no ESL connection is required just to start, but hangup at the end of a call
  requires ESL to be reachable.

### systemd unit example

`/etc/systemd/system/conviflow.service`:

```ini
[Unit]
Description=Convi-Flow FreeSWITCH media and conversation service
After=network-online.target freeswitch.service
Wants=network-online.target

[Service]
Type=simple
User=conviflow
Group=conviflow
WorkingDirectory=/opt/convi-flow
EnvironmentFile=/etc/convi-flow/convi-flow.env
ExecStart=/opt/convi-flow/.venv/bin/python -m conviflow --config /etc/convi-flow/convi-flow.yaml
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
```

`/etc/convi-flow/convi-flow.env` (placeholders only; mode `0600`, root-owned):

```bash
FREESWITCH_ESL_PASSWORD=__SET_BY_SECRET_MECHANISM__
VOICESTUDIO_API_KEY=__SET_BY_SECRET_MECHANISM__
CONVIFLOW_LLM_API_KEY=__SET_BY_SECRET_MECHANISM__
# Only when media Basic Auth is enabled:
# CONVIFLOW_MEDIA_USER=__SET_BY_SECRET_MECHANISM__
# CONVIFLOW_MEDIA_PASSWORD=__SET_BY_SECRET_MECHANISM__
```

Commands (after review and approval):

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now conviflow
systemctl status conviflow
journalctl -u conviflow -f
```

Before installing the unit, confirm that `freeswitch.service` is the correct unit
name on this host, that the `conviflow` user exists, that the virtual environment
path is correct, and that the service can read the YAML but not the secrets file
(it does not need to; systemd reads it). Harden iteratively and test each
directive on the target rather than copying a hardening profile blindly.

### nginx WSS proxy

Use this only when the media WebSocket must be reached through a public
hostname. The example is [commented and not for automatic installation](../../deploy/nginx/convi-flow.conf).
Key points:

- Put the `map` in nginx's `http` context, for example a `conf.d` snippet.
- Keep `location = /audio` exact and use `proxy_pass http://127.0.0.1:8091;`
  with no URI suffix, so `/audio` is preserved.
- Upgrade headers are required for WebSocket.
- Do not expose any other path on this hostname.
- If nginx enforces Basic Auth, the module must send credentials; see the
  Media Basic Auth section.

```nginx
# http context
map $http_upgrade $convi_flow_connection_upgrade {
    default upgrade;
    ''      close;
}

# server context - review before enabling
server {
    listen 443 ssl;
    server_name <CONVI_FLOW_MEDIA_HOSTNAME>;

    ssl_certificate     /etc/nginx/tls/<CONVI_FLOW_MEDIA_HOSTNAME>.fullchain.pem;
    ssl_certificate_key /etc/nginx/tls/<CONVI_FLOW_MEDIA_HOSTNAME>.private-key.pem;

    # Optional outer auth. If enabled, provision module credentials too.
    # auth_basic           "Convi-Flow media";
    # auth_basic_user_file /etc/nginx/<CONVI_FLOW_MEDIA_HOSTNAME>.htpasswd;

    location = /audio {
        proxy_pass http://127.0.0.1:8091;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $convi_flow_connection_upgrade;
        proxy_set_header Host $host;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }

    location / {
        return 404;
    }
}
```

```bash
sudo nginx -t
# Only after the test passes and the change is approved:
sudo systemctl reload nginx
```

When nginx terminates TLS, keep Convi-Flow on plain `ws://127.0.0.1:8091` and
leave `tls_certfile`/`tls_keyfile` unset. Do not configure both layers by
accident.

### TLS certificate

Two reviewed alternatives:

1. **nginx termination (recommended for a public hostname).** Obtain a
   certificate for the exact media hostname, install the full chain and private
   key at the reviewed paths, and keep the key owner-only. Renew with the
   approved ACME client and an approved reload hook.
2. **Direct TLS in Convi-Flow.** Set both `tls_certfile` and `tls_keyfile` in
   YAML. The media listener then wraps accepted sockets in TLS. The module must
   trust the certificate and validate the hostname; confirm that behavior with
   the approved module build. A self-signed certificate may be rejected.

Checks:

```bash
openssl x509 -in <CERTIFICATE_PATH> -noout -subject -issuer -enddate
openssl s_client -connect <CONVI_FLOW_MEDIA_HOSTNAME>:443 \
  -servername <CONVI_FLOW_MEDIA_HOSTNAME> -showcerts </dev/null
```

Do not paste private keys or full certificate dumps into tickets. Do not reload
nginx or FreeSWITCH outside the approved process.

### Backup and rollback

Before a change, record:

- repository commit and Convi-Flow version;
- `mod_audio_fork` checksum and build provenance;
- FreeSWITCH and FusionPBX versions;
- YAML hash (not its secret values), dialplan name and UUID, test extension;
- nginx and systemd unit hashes;
- change window, approver, and rollback owner.

Example backups (protect them; an environment file backup contains secrets):

```bash
sudo install -d -m 700 /root/convi-flow-backups/<DATE>
sudo cp -a /etc/convi-flow /root/convi-flow-backups/<DATE>/
sudo cp -a /etc/nginx/sites-available/<CONVI_FLOW_VHOST> /root/convi-flow-backups/<DATE>/
sudo cp -a /etc/freeswitch/autoload_configs/event_socket.conf.xml /root/convi-flow-backups/<DATE>/
```

For FusionPBX, export the dialplan XML through the GUI XML view or use
FusionPBX's own backup feature. Do not commit a full database dump containing
credentials and tenant data to a repository or ticket.

Rollback order (adapt to the approved plan):

1. Disable or delete the test dialplan in FusionPBX so no new call can fork.
2. Stop Convi-Flow: `sudo systemctl stop conviflow`.
3. Set `audio_fork_available: false` and restart or leave the service stopped.
4. Restore the nginx vhost if it changed; run `nginx -t`; reload only if approved.
5. Unload `mod_audio_fork` only if it was newly loaded and no call is using it.
6. Check `fs_cli -x "show channels"` for parked test channels and clean them up
   with approval.
7. Restore configuration files and confirm ownership and modes.
8. Record what was rolled back and what evidence was retained.

## Operator console (Admin UI and JSON API)

This is the Convi-Flow operator surface in this repository. It is a
dependency-free console served by `python -m conviflow.operator`, separate from
the inherited `admin_ui/` tree, which is kept only for attribution and
historical context.

### Runtime and data stores

- **Documented.** The entry point is `python3 -m conviflow.operator
  --host 127.0.0.1 --port 8088 --data-dir /var/lib/convi-flow`. Both host
  defaults are loopback. Binding a non-loopback host is refused unless
  `CONVIFLOW_ADMIN_USER` and `CONVIFLOW_ADMIN_PASSWORD` are both set.
- **Observed on the prepared host.** `convi-flow-operator.service` runs on
  `127.0.0.1:8088` with `--data-dir /var/lib/convi-flow`; `convi-flow.service`
  runs on `127.0.0.1:8091`. Confirm before relying on it:
  ```bash
  systemctl status convi-flow-operator.service convi-flow.service
  ss -ltnp '( sport = :8088 or sport = :8091 )'
  curl -sS -H 'Host: 127.0.0.1:8088' http://127.0.0.1:8088/health
  ```
- Three SQLite databases live under `--data-dir`: `agents.db`,
  `providers.db`, and `calls.db` (WAL mode). Provider records store an
  **environment variable name**, never a secret value. Do not publish or back
  up these databases without the same protection as call recordings: they
  contain agent prompts, call metadata, transcripts, and tool-call details.
- `conviflow/app.py` uses `operator.calls_db` (and optionally
  `operator.agents_db`) from the main YAML so the media service writes call
  start/finish, turns, and tool calls into the same `calls.db` the operator API
  reads. On the prepared host this points at
  `/var/lib/convi-flow/calls.db`. Keep both processes pointed at the same
  database path.

### HTTP API

All routes are served under the operator host. State-changing requests require
`Content-Type: application/json` and a JSON object body; `DELETE` returns `204`
with an empty body. Requests with a non-loopback `Host` or `Origin` are
rejected with `403`, and bodies larger than 1 MiB are rejected with `413`.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Liveness check: `{"status":"ok"}`. |
| `GET /api/settings` | Version, auth enabled/configured flags, and store paths. |
| `GET`, `POST /api/agents` | List or create agents (slug, name, prompt, greeting, provider, voice, enabled, tools policy). |
| `GET`, `PATCH`, `DELETE /api/agents/{slug}` | Read, update, or delete one agent. |
| `GET`, `POST /api/providers` | List or create providers (key, name, kind, base URL, credential env name, enabled, settings). |
| `GET`, `PATCH`, `DELETE /api/providers/{key}` | Read, update, or delete one provider. |
| `GET`, `POST /api/calls` | List calls (`limit`, `offset`, `agent`, `outcome`, `search` query parameters) or start a call record with a canonical lowercase UUID. |
| `GET /api/calls/summary` | Outcome counts; accepts `agent`. |
| `GET /api/calls/summary/by-agent` | Outcome counts grouped by `agent_slug`. |
| `GET /api/calls/{uuid}` | One call record, including `tool_calls` and `tool_errors` totals. |
| `POST /api/calls/{uuid}/finish` | Finalize an active call with an outcome and optional hangup cause. |
| `GET /api/calls/{uuid}/turns` | Chronological transcript turns (`limit`, `offset`). |
| `GET /api/calls/{uuid}/tool-calls` | Tool execution records (`limit`, `offset`, `tool`). |

Example read-only checks (no secrets shown):

```bash
curl -sS -H 'Host: 127.0.0.1:8088' http://127.0.0.1:8088/api/settings
curl -sS -H 'Host: 127.0.0.1:8088' 'http://127.0.0.1:8088/api/calls?limit=5'
curl -sS -H 'Host: 127.0.0.1:8088' http://127.0.0.1:8088/api/calls/summary
```

### Browser Admin UI

`GET /` and `GET /ui` return the single-page console from
`conviflow/operator/ui.py`. It refreshes every 5 seconds and provides:

- Summary KPI cards and an **By agent** outcome breakdown.
- **Agents** table with create, edit, and delete forms, including enabled state
  and a JSON tools policy field.
- **Providers** table with create, edit, and delete forms; credential fields take
  environment variable names only.
- **Recent calls** table with search by UUID or agent, outcome and agent filters,
  pagination, and a **Tools** column showing total tool calls and an error badge
  when `tool_errors > 0`.
- **Call detail** panel with the call record, tool-call table, chronological
  transcript table, and a Finish form for active calls.

The UI uses a token-based light/dark palette, dense tables, outcome badges,
labeled form fields, visible focus rings, an `aria-live` notice area, and
reduced-motion support. It is a seed console, not the inherited React application.

### Authentication

- **Documented.** When both `CONVIFLOW_ADMIN_USER` and
  `CONVIFLOW_ADMIN_PASSWORD` are provided to the operator process, API requests
  require HTTP Basic Auth; a half-configured pair fails closed. `401` on a
  direct API request returns `WWW-Authenticate: Basic realm="Convi-Flow"`; the
  console's own XHRs send `X-Requested-With: ConviFlowUI` and omit the challenge
  so the browser shows the in-page sign-in form instead of a native dialog.
  Credentials are held in `sessionStorage` and sent on subsequent API requests.
  Sign out clears them.
- **Operational note.** Basic credentials in `sessionStorage` are readable by
  scripts on the loopback origin for the lifetime of that browser tab. Do not
  enable authentication on a shared workstation or expose the operator origin
  through a reverse proxy without a separate reviewed design.
- Provision both values through the approved secret mechanism, never in YAML or
  this guide. Keep the operator bound to loopback; do not publish `8088` through
  nginx.

### systemd unit example

`/etc/systemd/system/convi-flow-operator.service` (adapt paths and user to the
target host):

```ini
[Unit]
Description=Convi-Flow operator JSON API
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=conviflow
Group=conviflow
WorkingDirectory=/opt/convi-flow
EnvironmentFile=/etc/convi-flow/convi-flow.env
ExecStart=/opt/convi-flow/.venv/bin/python -m conviflow.operator --host 127.0.0.1 --port 8088 --data-dir /var/lib/convi-flow
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/convi-flow

[Install]
WantedBy=multi-user.target
```

If Basic Auth is enabled, add `CONVIFLOW_ADMIN_USER` and
`CONVIFLOW_ADMIN_PASSWORD` as placeholders only in the root-owned `0600`
environment file. Verify the operator API before and after any restart with
`/health` and `/api/calls?limit=1`.

## End-to-end test procedure

This is a controlled test plan, not a claim that it has been run. Every command
and call must be executed in the approved window on an isolated test route.

### Preconditions

- Written approval for the module, the dialplan, the config flag, and the test
  call.
- A registered test extension and an isolated test number.
- The service installed, `--check-config` passing, and a rollback ready.
- FreeSWITCH, VoiceStudio, the LLM provider, and nginx reachable as intended.
- A second operator available to watch logs if the change policy requires it.
- No production traffic on the test context or DID.

### Procedure

1. **Confirm the instance and module.**
   ```bash
   ps -o user,pid,args -C freeswitch
   ss -ltnp '( sport = :8021 )'
   fs_cli -x "version"
   fs_cli -x "module_exists mod_audio_fork"
   ```
   Expected: the intended FreeSWITCH instance owns 8021 and the approved module
   reports `true`.

2. **Validate the Convi-Flow configuration offline.**
   ```bash
   python3 -m conviflow --check-config --config /etc/convi-flow/convi-flow.yaml
   ```
   Expected: a redacted summary with environment variable names and
   `audio_fork_available: true` only if the approved change enabled it.

3. **Start Convi-Flow and confirm the listener.**
   ```bash
   sudo systemctl start conviflow
   systemctl status conviflow
   journalctl -u conviflow -n 50 --no-pager
   ss -ltnp '( sport = :8091 )'
   ```
   Expected: active service, the media listener log line, and a loopback-only
   listener.

4. **Start log capture.**
   ```bash
   journalctl -u conviflow -f
   sudo tail -F /var/log/freeswitch/freeswitch.log
   ```
   Keep captured logs local and redacted.

5. **Register the test phone.**
   ```bash
   fs_cli -x "show registrations"
   ```
   Expected: the test extension is registered. Redact IP addresses and user
   names before sharing.

6. **Enable the test dialplan and confirm the effective XML.**
   ```bash
   fs_cli -x "reloadxml"
   fs_cli -x "xml_locate dialplan context <DOMAIN_NAME>" | grep -n -A 12 "convi-flow"
   ```
   Expected: the reviewed condition and actions appear in the tenant context.
   If `reloadxml` is not part of the approved procedure, use the FusionPBX
   mechanism documented for the install.

7. **Place the test call** from the registered phone to the test number.
   Expected sequence:
   - the dialplan answers;
   - `mod_audio_fork` starts;
   - Convi-Flow logs an accepted media WebSocket for the call;
   - the greeting is audible;
   - speaking one sentence and pausing produces a reply;
   - saying a configured goodbye phrase plays the goodbye and ends the call.

8. **Inspect the live channel** (from a second terminal, with the call UUID):
   ```bash
   fs_cli -x "show channels like 7XXX"
   fs_cli -x "uuid_getvar <CALL_UUID> uuid"
   fs_cli -x "uuid_getvar <CALL_UUID> call_uuid"
   fs_cli -x "uuid_getvar <CALL_UUID> api_on_answer"
   ```
   Expected: the UUID is canonical lowercase, `api_on_answer` contains the
   reviewed fork command, and `call_uuid` either matches or is absent (the
   metadata path is what Convi-Flow uses). Do not run `uuid_dump`.

9. **Confirm cleanup after hangup.**
   ```bash
   fs_cli -x "show channels like 7XXX"
   fs_cli -x "uuid_exists <CALL_UUID>"
   ```
   Expected: the channel is gone and Convi-Flow logs no hangup failure. If the
   channel is still parked, treat it as a failure and clean it up with approval.

10. **Check the service is still healthy.**
    ```bash
    systemctl status conviflow
    journalctl -u conviflow -n 100 --no-pager
    ```
    Expected: active service, no traceback, no repeated reconnect loop.

11. **Test one failure path deliberately** (optional, approved, test channel
    only). For example, set a wrong media Basic Auth value in the module
    variables and confirm the handshake is rejected with `401`, then restore the
    approved values. Or stop Convi-Flow during a second test call and confirm the
    parked channel behavior on this FreeSWITCH build. Record the observed
    behavior; do not assume it.

12. **Test a restart between calls.**
    ```bash
    sudo systemctl restart conviflow
    systemctl status conviflow
    ```
    Place another test call. Expected: the new call completes normally. A restart
    during a call is a different case: expect media disconnection and a possible
    parked channel; confirm and clean up with approval.

13. **Close the test.**
    Disable the test dialplan, stop the service if it is not going live, restore
    any temporary settings, and attach the evidence to the change record.

### Evidence to record

- Date, operator, approver, and change window.
- FreeSWITCH, FusionPBX, Convi-Flow, module, and nginx versions/checksums.
- Test extension, dialplan name/UUID, and test call UUIDs.
- Redacted journal and FreeSWITCH log excerpts around the call.
- Observed greeting, one successful turn, goodbye, and cleanup result.
- Any failure path and its observed behavior.
- Rollback decision.

Do **not** record passwords, API keys, Authorization headers, full
`uuid_dump` output, or unredacted environment files.

## Troubleshooting table

| Symptom | Likely cause | Check | Safe action |
| --- | --- | --- | --- |
| Service exits with `audio_fork_available must be explicitly enabled` | Gate still `false` | YAML value | Enable only after module approval. |
| Service exits with `Address already in use` | Port 8091 (or another configured port) occupied | `ss -ltnp '( sport = :8091 )'` | Stop the conflicting process or change the port everywhere consistently. |
| Module handshake gets `401 Unauthorized` | Wrong path, missing/mismatched Basic Auth, or another handshake error | Module URL path, YAML env names, environment values, nginx auth | Fix one layer at a time; remember 401 is not only a password error. |
| Log: `Media basic auth credentials are unavailable` | YAML names set, environment values missing | `systemctl show conviflow -p EnvironmentFiles`, env file presence (not contents) | Provision both values or unset both names deliberately. |
| Log: `ESL authentication failed` | Wrong ESL password or ACL rejection | `fs_cli -H 127.0.0.1 -P 8021` from the same host | Correct the approved secret or ACL; never print the value. |
| Log: `Could not hang up call <uuid>` | ESL unreachable, missing metadata `callUuid`, or non-canonical UUID | `uuid_getvar`, `uuid_exists`, journal | Fix metadata to `${uuid}` and ESL reachability; clean up the channel with approval. |
| Greeting is silent | TTS failure, wrong voice/model, VoiceStudio unreachable | Journal provider error, `GET /v1/models`, VoiceStudio health | Correct the model/voice or endpoint; retest. |
| Caller speech is ignored | Energy threshold too high, wrong sample rate, muted caller, or audio arriving during playback | Journal, channel variables, test recording | Confirm 16 kHz; tune `energy_threshold` only with evidence. |
| Reply audio is fast, slow, or robotic | `tts_source_sample_rate` does not match VoiceStudio output | VoiceStudio response format and rate | Align the rate; confirm `tts_response_format`. |
| No media connection reaches Convi-Flow | Fork URL wrong, module not loaded, service down, firewall, nginx 502 | `ss`, nginx error log, journal, redacted channel vars | Correct the URL/module/service one at a time. |
| Call stays parked after goodbye | Final marker/playout issue, ESL hangup failure, `callUuid` absent | Journal, `uuid_exists`, `show channels` | Fix metadata/ESL; kill the test channel with approval. |
| `max_sessions reached` in journal | Concurrency limit | `max_sessions`, active channels | Raise only after capacity review. |
| nginx `502`/`504` on `/audio` | Backend not listening or wrong proxy target | `ss`, `nginx -t`, error log | Fix the backend or proxy target. |
| TLS handshake fails | Wrong chain, hostname, or untrusted certificate | `openssl s_client`, module TLS behavior | Install a valid chain or terminate at nginx; do not disable verification blindly. |
| FusionPBX dialplan does not match | Wrong context, order, regex, or disabled route | `xml_locate`, Dialplan Manager | Correct the condition/order; reload in the approved window. |
| `reloadxml` does not change routing | FusionPBX cache or database not updated | Generated XML in the GUI | Use the documented FusionPBX cache mechanism; do not edit core files. |
| `fs_cli` commands affect the wrong switch | Multiple FreeSWITCH instances | `ps`, `ss -ltnp`, `fs_cli -x "version"` | Point `fs_cli` at the intended host/port. |
| Operator `/health` or `/` returns `403 host not allowed` | Non-loopback `Host` or `Origin` header | Request headers, vhost/proxy config | Access the operator on `127.0.0.1`; do not publish `8088`. |
| Operator API returns `401 Unauthorized` | Auth enabled and credentials missing, or only one auth variable set | `/api/settings` (`auth_configured`), env name presence only | Sign in through the UI or supply paired Basic Auth; provision both env vars or unset both. |
| Admin UI shows no calls after a test call | `operator.calls_db` unset or pointing to a different file than the operator `--data-dir` | Main YAML `operator.calls_db`, operator unit `--data-dir`, `calls.db` path | Point both processes at the same `calls.db`; restart the operator after a path change. |
| Operator write returns `415` or `413` | Missing `application/json` content type or body over 1 MiB | Client request headers and body size | Send JSON with the correct content type; split or reduce oversized payloads. |

## Common failure modes and limitations

- **Half-duplex by default.** Unless `conversation.barge_in_enabled` is
  enabled, Convi-Flow discards caller audio while it is speaking. Operators
  should not report this as a bug without enabling and validating barge-in
  first.
- **Missing or malformed `callUuid`.** Convi-Flow accepts only canonical
  lowercase UUIDs. A hand-typed or uppercase value can leave the channel parked
  after the conversation.
- **The fail-closed flag is not a module kill switch.** A dialplan can start
  `uuid_audio_fork` even when Convi-Flow is stopped. Keep the dialplan disabled
  outside the test window.
- **Fire-and-forget fork start.** `api_on_answer` runs the API command without
  the Convi-Flow service's retry logic. A failed start may leave the caller
  parked with silence.
- **Long provider timeouts occupy slots.** A slow STT/LLM/TTS request holds a
  media session until the configured timeout.
- **No persistence across restarts.** In-flight conversations are lost when the
  service restarts; there is no resume.
- **No stereo deinterleaving.** `stereo` is rejected. Use `mono` or `mixed`.
- **Two TLS designs.** Terminate at nginx or enable direct TLS in YAML, not both
  by accident.
- **VoiceStudio is only speech.** It does not provide `/v1/chat/completions`;
  a separate LLM provider is required.
- **Version-sensitive FusionPBX GUI.** Menu names, action fields, and XML views
  change between releases. Always confirm on the running install.
- **Unlicensed module source.** `mod_audio_fork` cannot be vendored or
  redistributed from this repository. Any build needs separate approval.
- **Single-process thread pool.** Capacity is bounded by `max_sessions`, but one
  slow provider call still consumes a slot.

## Security checklist

- [ ] ESL listens only on `127.0.0.1:8021`, is firewalled, and has a unique,
      rotated password stored outside the repository.
- [ ] An ESL ACL is used where the install supports it, and the default vendor
      password is not in use.
- [ ] The media listener is bound to loopback. Any public exposure goes through
      a reviewed nginx WSS vhost with Basic Auth or another approved control.
- [ ] `8088`, `8090`, `8040`, `8091`, and `8021` are not reachable from
      untrusted networks; the operator API and Admin UI stay loopback-only.
- [ ] If operator Basic Auth is enabled, both auth environment variables are
      provisioned through the approved secret mechanism and the operator
      browser session is not shared with untrusted users.
- [ ] Operator SQLite databases under `/var/lib/convi-flow` are protected like
      call evidence and never committed or published; provider records contain
      env var names only.
- [ ] Convi-Flow YAML contains environment variable names only.
- [ ] Secrets live in a protected environment file (`0600`, root-owned) or a
      secret manager, never in YAML, XML, dialplans, unit files, shell history,
      tickets, or git.
- [ ] `--check-config` output was reviewed and contains no secret values.
- [ ] TLS private keys are owner-only; the certificate chain is valid for the
      exact hostname; renewal and reload are owned.
- [ ] FusionPBX is served over HTTPS, admin accounts are least-privilege, and
      MFA is enabled where supported.
- [ ] The test extension and DID are isolated from production routes.
- [ ] `mod_audio_fork` provenance, checksum, license position, and compatibility
      were approved and recorded.
- [ ] `audio_fork_available` is `false` outside an approved test.
- [ ] Logs are redacted before sharing; `uuid_dump` output and Authorization
      headers are never pasted.
- [ ] Backups that contain secrets are encrypted or stored on protected media.
- [ ] Provider egress is restricted to the intended VoiceStudio and LLM
      endpoints.
- [ ] `max_sessions`, provider timeouts, and park timeout are set for the
      expected load.
- [ ] A rollback plan, change window, and on-call owner exist.
- [ ] The test route is disabled and evidence is recorded after the test.

## Related documents

- [Migration to Convi-Flow](MIGRATION.md)
- [FusionPBX and FreeSWITCH dialplan guidance](FUSIONPBX_DIALPLAN.md)
- [Convi-Flow example configuration](../../config/convi-flow.example.yaml)
- [Commented nginx example](../../deploy/nginx/convi-flow.conf)
- [Repository instructions](../../AGENTS.md)
