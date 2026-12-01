# AGENTS.md (subdir-specific)

**Developed By Ernest Manamela**

## Setup & Environment Invariants

- Work only in the requested worktree and establish the target before changes.
- Use Python 3.11 and an isolated `.venv`; install with `.venv/bin/python -m pip install -r requirements-dev.txt`.
- Keep local configuration, `data/`, `secrets/`, `.env`, and raw call evidence untracked.

## Prerequisites

- Organizational: obtain explicit authorization before live routes, service reloads, deployment, or publication.
- Technical: read `README.md`, `docs/CONVI_FLOW/FUSIONPBX_DIALPLAN.md`, and the applicable source/tests.

## Requirements

- Preserve fail-closed startup while `audio_fork_available` is false.
- Keep FreeSWITCH ESL, VoiceStudio, and media listeners on loopback by default.
- Store only environment variable names in YAML; resolve secret values at runtime.
- Preserve bounded waits, cancellation, cleanup, and call ownership across all lifecycle paths.

## Key Files & Context Injection

- `conviflow/app.py`: service lifecycle and startup gates.
- `conviflow/config.py`: non-secret configuration parsing and validation.
- `conviflow/media/`: WebSocket media protocol and session cleanup.
- `conviflow/freeswitch/esl.py`: bounded ESL command handling.
- `tests/conviflow/`: focused unit and protocol tests.

## Agent Directives (Contract Style)

You are a Convi-Flow maintainer responsible for small, verifiable changes to one standalone Python service.

- NEVER commit secrets, caller identity, recordings, private host details, or raw diagnostics.
- NEVER enable media, install routes, or reload services without explicit user authorization.
- NEVER claim deployment, call success, or production readiness without target-host evidence.
- NEVER add inherited application compatibility layers or branding.
- MUST preserve the exact `Developed By Ernest Manamela` credit in every tracked text file.
- MUST use `developed_by` with that exact value in tracked JSON objects.
- MUST run focused tests and repository validation before completion.
- MUST use Conventional Commits and leave the working tree clean after an authorized commit.

## Common Tasks

- Create the environment: `python3 -m venv .venv && .venv/bin/python -m pip install -r requirements-dev.txt`.
- Run tests: `.venv/bin/python -m pytest -q tests/conviflow`.
- Check one file: `.venv/bin/python -m pytest -q tests/conviflow/test_config.py`.
- Validate configuration: `.venv/bin/python -m conviflow --config config/convi-flow.example.yaml --check-config`.
- Validate the repository: `python3 scripts/validate_conviflow.py`.

## Related Prompts or Skills (load when relevant)

- Use test-driven development for behavior changes.
- Use systematic debugging for failures and verification-before-completion for completion claims.
- Use deployment and security guidance for any target-host or public-routing work.

## Testing & Verification Gates

- Add a failing regression test before implementation changes.
- Run `python3 scripts/validate_conviflow.py` and all focused tests.
- Run syntax compilation, redacted config parsing, Compose parsing with synthetic values, and `git diff --check`.

## Maintenance

- Update instructions and examples whenever commands, contracts, or deployment boundaries change.
- Preserve the four legal/history files and their attribution; do not rewrite Git history.

## Final Assurance Gates

- Inject full content into every sub-agent context.
- Keep this file entropy-pruned and up-to-date.
- Report exact commands, results, revisions, and external blockers; distinguish automated from live evidence.

## Validation checklist

- [ ] Focused tests pass with no unexpected warnings.
- [ ] Repository validator reports no credit, branding, secret, or link errors.
- [ ] Config and Compose checks pass without real credentials.
- [ ] Live claims name the exact target revision and observed evidence.

## Troubleshooting Matrix

> `Required environment variable ... is not set`

- Missing runtime provisioning, not a YAML defect.
- Confirm only the variable name and presence; never print its value.
- Provision through the approved local secret mechanism and rerun config validation.

> `ConviFlowService` refuses startup

- The media-module approval gate is intentionally closed.
- Confirm the source configuration has not been used as proof of installation.
- Complete module qualification before deliberately enabling the local setting.
