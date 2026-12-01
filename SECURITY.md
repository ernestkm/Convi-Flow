# Convi-Flow security policy

**Developed By Ernest Manamela**

## Reporting

Report suspected vulnerabilities through a private GitHub security advisory:
<https://github.com/ernestkm/Convi-Flow/security/advisories/new>.

Include the affected revision, impact, reproduction conditions, and a minimal
synthetic reproducer. Do not include credentials, private keys, caller identity,
recordings, private host details, or unredacted logs. Do not open a public issue
for an unresolved vulnerability.

## Handling expectations

Reports are reviewed on a best-effort basis. Reproducible details help triage, but
no response-time or fix-time guarantee is made. Coordinate disclosure with the
maintainer and allow remediations to be verified before publication.

## Deployment requirements

- Keep credentials in approved runtime secret stores, never in Git or YAML.
- Preserve loopback bindings and existing ACLs by default.
- Keep `audio_fork_available: false` until the exact media module is licensed,
  pinned, built, and validated.
- Require explicit approval for dialplan, nginx, DNS, certificate, and service
  changes; maintain a tested rollback.
- Treat public WSS authentication, TLS verification, and `/` returning 404 as
  separate acceptance checks.

The local automated suite is not a substitute for target-host security or call
qualification.
