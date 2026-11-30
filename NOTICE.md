# Convi-Flow attribution and adaptation notice

Convi-Flow is derived from **AVA Core — AI Voice Agent for Asterisk**:

- Upstream project: <https://github.com/hkjarral/AVA-AI-Voice-Agent-for-Asterisk>
- Derivation point: upstream tag `v7.7.5`
- Upstream commit: `05cf7d623e2a82ecac244258d9955130c75d35d6`
- Upstream license: MIT, preserved in [`LICENSE`](LICENSE)
- Upstream contributors: preserved in [`CONTRIBUTORS.md`](CONTRIBUTORS.md)
- Upstream release history: preserved in [`CHANGELOG.md`](CHANGELOG.md) and Git history

The original MIT copyright notice and permission terms remain intact. Convi-Flow
changes are also provided under the same MIT license. Nothing in this adaptation
claims endorsement by the upstream authors.

## Convi-Flow changes

The `conviflow` package adds a FreeSWITCH/FusionPBX-oriented integration using
`mod_audio_fork`, VoiceStudio STT/TTS, and a separate OpenAI-compatible chat
provider. Related examples, tests, packaging, and documentation identify the new
adaptation without renaming established upstream runtime identifiers.

## Third-party module boundary

`W1ck3dZA/mod_audio_fork` is **not vendored or redistributed** in this repository.
No license file was found in the reviewed upstream module tree. Any future local
build must use a separately reviewed and pinned source artifact, comply with the
FreeSWITCH version constraints, and receive explicit deployment approval. The
example configuration leaves `audio_fork_available` set to `false` until that
validation is complete.

Historical AVA documentation, links, screenshots, provider integrations, and
Asterisk-specific instructions remain part of the inherited source tree. They
are retained for reference and do not imply that those components have been
rebranded, migrated, or qualified for the Convi-Flow FreeSWITCH deployment.
