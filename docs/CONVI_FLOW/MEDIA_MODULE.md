# Media module build evidence

**Developed By Ernest Manamela**

> **Build-only qualification.** On 2026-12-01, the pinned module compiled and
> passed non-live checks against the observed FreeSWITCH `1.11.4-release`
> development files. The module was not installed into FreeSWITCH, loaded, or
> reloaded. No service was restarted, no route was installed or changed, and no
> call was placed. `audio_fork_available` remains `false`; this is not a runtime,
> media-quality, successful-call, or production-readiness claim.

## Source, license, and command contract

- Upstream: `https://github.com/mindigest/mod_audio_fork.git`
- Exact revision: `52c842e944e1b3dbc6bdba328b5d74e173e613db`
- License at that revision: MIT, with copyright notices for Drachtio
  Communications Services, LLC (2023) and roycai (2026).
- Pinned `LICENSE` SHA-256:
  `3f8025bdfd611a89c191a001f31909a07a56ef26bb556f79a03f82078643bd74`.
- Built artifact SHA-256:
  `dae67c99f730fe6ddaad3cee7aab98e490436feb2b222980c7afbd18beb428b9`.

The pinned `mod_audio_fork.c` has a ten-element argument array and explicitly
parses argument positions 7, 8, and 9 as bidirectional audio enable, binary
stream enable, and binary stream sample rate. Its extended start shape is:

```text
uuid_audio_fork <uuid> start <ws-url> <mix-type> <sampling-rate> <bugname> <metadata> <bidirectionalAudio_enabled> <bidirectionalAudio_stream_enabled> <bidirectionalAudio_stream_samplerate>
```

This supports the reviewed Convi-Flow command:

```text
uuid_audio_fork <uuid> start ws://127.0.0.1:8091/audio mixed 16000 conviflow {"callUuid":"<uuid>"} true true 16000
```

The numeric `16000` sampling argument passes the pinned source's
multiple-of-8000 validation. Convi-Flow continues to allow only `mono` or
`mixed`, even though the module also accepts `stereo`. See the
[dialplan contract](FUSIONPBX_DIALPLAN.md); that document remains a file-only
example and does not authorize applying the command.

## Host prerequisites and dependency installation

Observed build inputs:

| Input | Observed version |
| --- | --- |
| FreeSWITCH runtime and `pkg-config` metadata | `1.11.4-release` |
| CMake | `3.25.1` |
| GCC/G++ | `12.2.0` |
| build-essential package | `12.9` |
| libwebsockets development package | `4.1.6-3` |
| SpeexDSP development package | `1.2.1-1` |
| Boost development package | `1.74.0.3` (`libboost1.74-dev` `1.74.0+ds1-21`) |

FreeSWITCH headers and `libfreeswitch.so` were already present at the standard
CMake discovery paths. The `freeswitch-dev` package was not installed. Only the
missing libwebsockets and Boost prerequisites were requested from the host
package manager:

```bash
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libwebsockets-dev libboost-dev
```

The transaction installed nine new packages: the two requested packages,
`libboost1.74-dev`, `libcap-dev`, `libev-dev`, `libwebsockets17`, and the three
`libwebsockets-evlib-*` packages. It upgraded and removed zero packages. The
package manager emitted existing pending-kernel and service-restart
recommendations; none was actioned. FreeSWITCH's active-enter timestamp remained
earlier than this task.

## Reproducible build commands

The source, out-of-tree build, artifact, logs, and evidence were kept under
`/root/convi-flow-build`, outside the Convi-Flow Git worktree. The following
commands were run exactly with those absolute paths:

```bash
cmake -S /root/convi-flow-build/mod_audio_fork -B /root/convi-flow-build/build -DCMAKE_BUILD_TYPE=Release -DFREESWITCH_MOD_DIR=/root/convi-flow-build/install-root/mod
cmake --build /root/convi-flow-build/build --parallel
```

`FREESWITCH_MOD_DIR` only records a private destination in the build
configuration; no install target was run. Configuration found FreeSWITCH at
`/usr/include/freeswitch` and `/usr/lib/libfreeswitch.so`, libwebsockets `4.1.6`,
SpeexDSP `1.2.1`, and the Boost circular-buffer header. The build produced
`mod_audio_fork.so` and completed with two upstream unused-parameter warnings
for `cmd` and `session` in `fork_version_function`.

The copied artifact is a 64-bit x86-64 ELF shared object. `ldd` reported no
missing libraries, and `nm -D --defined-only` confirmed
`mod_audio_fork_module_interface`, `mod_audio_fork_load`, and
`mod_audio_fork_shutdown`.

## Non-live verification

| Check | Result |
| --- | --- |
| `ws_uri_test` | 44 checks passed |
| `throttle_test` | 16 checks passed |
| `json_escape_test` | 17 checks passed |
| `media_fill_test` | 9 checks passed |
| Convi-Flow media protocol and PCM/HTTP tests | 34 tests passed |

The four upstream executables were run directly from the private build tree.
The Convi-Flow checks used synthetic sockets and messages, including the
extended fork command, binary and JSON playback, control messages, WebSocket
framing, authentication, and failure handling. No listener or live FreeSWITCH
API was needed.

Upstream `tests/smoke.sh` was not run because it installs and loads the module,
restarts a FreeSWITCH container, and probes the live API. Upstream
`tests/protocol_test.sh` and `tests/contention_test.sh` were not run because
they require a loaded module, an inline dialplan, and originated calls. Those
checks remain separate, explicitly authorized runtime work. The upstream suite
also documents its own limits around audible playback, mark round trips,
resampling quality, contention observation, and memory-safety soak testing.

## Private evidence boundary

Raw evidence remains outside Git under `/root/convi-flow-build`:

- `artifacts/mod_audio_fork.so` — built module, not installed;
- `evidence/source-revision.txt`, `LICENSE.mod_audio_fork`, and
  `protocol-source-check.txt` — revision, license, and extended-argument proof;
- `evidence/packages-before.tsv`, `packages-after.tsv`, and
  `host-prerequisites-*.txt` — dependency snapshots and versions;
- `evidence/mod_audio_fork.cyclonedx.json` — 17-component dependency SBOM with
  SHA-256 `b7dbea6b76a30fdf25a3772041c1d976e2cdafcfaf3dfb509e543ce7b484f7df`;
- `evidence/mod_audio_fork.so.*` — checksum, file, linkage, and symbol evidence;
- `logs/apt-install.log`, `cmake-configure.log`, `cmake-build.log`, upstream unit
  logs, and `conviflow-protocol-tests.log` — exact command output.

The complete SBOM was validated against the official CycloneDX 1.5 JSON schema
from `https://cyclonedx.org/schema/bom-1.5.schema.json` (schema SHA-256
`a00fcba23a44b72179ac1f288be4c3529b59f6e1b3719709a40685f177516b46`). The
validator was `check-jsonschema` `0.40.0` with `jsonschema` `4.26.0`, installed
in the isolated `/root/convi-flow-build/schema-validation-venv` environment:

```bash
/root/convi-flow-build/schema-validation-venv/bin/check-jsonschema --schemafile /root/convi-flow-build/schema/cyclonedx-1.5/bom-1.5.schema.json /root/convi-flow-build/evidence/mod_audio_fork.cyclonedx.json
```

Result: `ok -- validation done`. This is full-document schema validation, not a
JSON syntax-only check. The schema and validation logs remain in the private
`schema/cyclonedx-1.5` and `logs` evidence directories.

The next boundary is a separately approved installation/load and protocol
qualification stage. Only after that stage may a local configuration
deliberately enable `audio_fork_available`. The source example remains
fail-closed; follow the [deployment and rollback runbook](DEPLOYMENT.md).
