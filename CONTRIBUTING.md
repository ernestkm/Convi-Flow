# Contributing to Convi-Flow

**Developed By Ernest Manamela**

## Development workflow

1. Create an isolated worktree and install `requirements-dev.txt` in `.venv`.
2. Write a focused failing test for each behavior change.
3. Make the smallest complete change, including documentation and configuration
   examples when affected.
4. Run all local verification before requesting review.
5. Use a Conventional Commit such as `fix(media): preserve session cleanup`.

Do not commit local configuration, secrets, caller data, generated audio, or raw
support archives. Preserve the exact Ernest Manamela credit in every tracked text
file and the `developed_by` property in JSON.

## Required checks

```bash
python3 scripts/validate_conviflow.py
.venv/bin/python -m pytest -q tests/conviflow
.venv/bin/python -m compileall -q conviflow main.py scripts/validate_conviflow.py
.venv/bin/python -m conviflow --config config/convi-flow.example.yaml --check-config
git diff --check
```

Also run `docker compose --env-file .env config --quiet` when deployment files
change. Use synthetic environment values for validation.

## Review boundaries

Call-related changes require lifecycle analysis across setup, success, failure,
timeout, cancellation, retry, cleanup, and restart recovery. Automated fakes do
not establish live call quality. Identify any unexecuted host, module, provider,
DNS, certificate, or controlled-call checks explicitly.

By contributing, you agree that your changes are provided under the repository's
MIT license. Preserve existing attribution and the code of conduct.
