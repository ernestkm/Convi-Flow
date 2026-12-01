# Convi-Flow

**Developed By Ernest Manamela**

Convi-Flow is a standalone FusionPBX/FreeSWITCH voice-agent service. It connects
FreeSWITCH call control and forked media to VoiceStudio speech-to-text/text-to-speech
and a separate OpenAI-compatible chat model.

## Status

The source includes fail-closed configuration, media-session handling, provider
clients, deployment examples, and focused automated tests. Controlled target
checks established limited authenticated binary-media flow, but the real STT
path failed before a conversation completed. No production-readiness or
successful-conversation claim is implied. The source example keeps
`audio_fork_available` as `false`; a private runtime may enable it only after a
pinned, license-verified media module is installed and validated on the target.

## Repository layout

- `conviflow/` — service, configuration, ESL, media, and provider implementation.
- `tests/conviflow/` — isolated tests using synthetic data and local fakes.
- `config/convi-flow.example.yaml` — non-secret source configuration.
- `deploy/nginx/convi-flow.conf` — commented public WSS example.
- `docs/CONVI_FLOW/` — dialplan, deployment, rollback, and migration guidance.
- `scripts/validate_conviflow.py` — branding, secret-marker, and local-link checks.

## Local setup

Python 3.11 is required.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp config/convi-flow.example.yaml config/convi-flow.local.yaml
cp .env.example .env
```

Both copied files are ignored by Git. Keep credentials in environment variables
or the local ignored `.env` file used by your process manager. Never put
credential values in YAML or commit `.env`. The example references these required
values:

- `FREESWITCH_ESL_PASSWORD`
- `VOICESTUDIO_API_KEY`
- `CONVIFLOW_LLM_API_KEY`

Optional media Basic Auth uses `CONVIFLOW_MEDIA_USER` and
`CONVIFLOW_MEDIA_PASSWORD` together.

Validate the redacted configuration without opening listeners:

```bash
.venv/bin/python -m conviflow \
  --config config/convi-flow.local.yaml --check-config
```

## Verification

```bash
python3 scripts/validate_conviflow.py
.venv/bin/python -m pytest -q tests/conviflow
.venv/bin/python -m compileall -q conviflow main.py scripts/validate_conviflow.py
.venv/bin/python -m conviflow \
  --config config/convi-flow.example.yaml --check-config
```

The repository validator includes the local Markdown link checker. Validate
Compose with synthetic values, never real credentials in shell history:

```bash
FREESWITCH_ESL_PASSWORD=ci-validation-only \
VOICESTUDIO_API_KEY=ci-validation-only \
CONVIFLOW_LLM_API_KEY=ci-validation-only \
docker compose config --quiet
git diff --check
```

## Container build

Copy `.env.example` to `.env`, provision values locally, and create
`config/convi-flow.local.yaml`. Compose mounts that file read-only at runtime.
Build and validate without starting a listener:

```bash
docker compose --env-file .env config --quiet
docker compose --env-file .env build
```

Start the service only after host-specific module, provider, network, and rollback
review is complete and the local configuration deliberately enables media:

```bash
docker compose --env-file .env up -d
```

The container uses host networking to reach loopback FreeSWITCH and VoiceStudio
services. No media port is published. Review this model before using another
container network.

## Deployment and rollback boundaries

Follow the [deployment and rollback runbook](docs/CONVI_FLOW/DEPLOYMENT.md) for
staged runtime review, controlled-call qualification, public WSS, restoration
order, and unresolved external prerequisites. Also read the
[FusionPBX dialplan guidance](docs/CONVI_FLOW/FUSIONPBX_DIALPLAN.md) and
[commented nginx example](deploy/nginx/convi-flow.conf).

Module installation, route or service changes, DNS, certificate issuance, public
routing, and controlled calls require separate approval and target-host
verification. The examples perform no live changes. The planned public hostname
is unresolved, no media module is vendored, and no production-readiness or
successful-call claim is made.

See [migration boundaries](docs/CONVI_FLOW/MIGRATION.md),
[contributing](CONTRIBUTING.md), [security](SECURITY.md), and the
[attribution notice](NOTICE.md).
