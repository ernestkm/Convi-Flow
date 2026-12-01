# Convi-Flow attribution and adaptation notice

**Developed By Ernest Manamela**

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

The `conviflow` package provides a FreeSWITCH/FusionPBX-oriented integration using
`mod_audio_fork`, VoiceStudio STT/TTS, and a separate OpenAI-compatible chat
provider. The current branch contains only standalone Convi-Flow source, tests,
configuration, deployment assets, instructions, and legal/history records.

## Third-party module boundary

No media-module source or binary is vendored or redistributed in this repository.
Any local build must use a separately pinned, license-verified source artifact,
comply with the target FreeSWITCH version constraints, and pass protocol review.
The example configuration leaves `audio_fork_available` set to `false` until that
validation is complete.

The current source tree contains no inherited application documentation, images,
provider integrations, or operating instructions. Those historical artifacts
remain only in unchanged Git history for attribution and audit purposes. They are
not Convi-Flow functionality, installation or deployment guidance, or evidence of
current compatibility.
