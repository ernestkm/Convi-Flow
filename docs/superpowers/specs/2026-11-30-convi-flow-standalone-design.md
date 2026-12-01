# Convi-Flow standalone system design

**Developed By Ernest Manamela**

## Intent

Convi-Flow will be a clean, standalone FusionPBX/FreeSWITCH voice-agent system
that uses the full product idea learned from the inherited voice-agent source,
without retaining that project's product branding, inherited PBX application tree,
operator UI, images, or instructions. The public repository and the deployed
system will present one identity only: **Convi-Flow — Developed By Ernest
Manamela**.

## Goals

- Remove the inherited application and its documentation from the
  current branch; retain only Convi-Flow code, instructions, tests, deployment
  assets, and legal notices.
- Put the exact phrase `Developed By Ernest Manamela` in every retained project
  text file using syntax appropriate to that file. JSON files will use a
  `developed_by` property. Binary assets, if any are added later, must carry the
  same credit in their metadata or adjacent manifest.
- Replace the README, contributor instructions, deployment instructions, examples,
  GitHub description, and repository topics with Convi-Flow-only guidance.
- Preserve the original MIT license and a concise legal attribution notice. This
  is legal attribution, not product branding. Git history remains intact. The
  only legacy-branding scan exceptions are `LICENSE`, `NOTICE.md`,
  `CONTRIBUTORS.md`, and `CHANGELOG.md`; update the notice so it no longer says
  the inherited application documentation remains in the source tree.
- Keep secrets out of Git, logs, public documents, and command output.
- Complete the authorized deployment work in reversible stages and verify real
  behavior before making production-readiness claims.

## Non-goals and anti-goals

- No inherited PBX compatibility layer or inherited application runtime identifiers.
- ~~No inherited Admin UI, provider catalog, campaign system, or legacy documentation
  presented as Convi-Flow functionality.~~ Superseded on 2026-12-01 by the project
  owner; see the addendum below. Inherited-branded UI code still may not be
  presented as-is: any Admin UI port must present a single Convi-Flow identity.
- No rewrite of Git history and no removal of required MIT attribution.
- No vendoring or redistribution of third-party code whose license cannot be
  verified.
- No claim of successful deployment until module compatibility, media, provider,
  call cleanup, shutdown, and public routing are validated on the actual host.

## Approaches considered

1. **Standalone Convi-Flow (selected by the user).** Remove the inherited
   application tree and retain only the standalone system. This is the smallest,
   clearest product and instruction surface.
2. **Rebrand the inherited tree.** This would retain more inherited functionality
   but would leave contradictory inherited PBX instructions and would not be clean.
3. **Start an orphan repository.** This was rejected because preserving history
   and attribution is safer and auditable.

## Repository construction

1. Create an explicit retention allowlist before deleting anything: standalone
   code, `tests/conviflow/`, Convi-Flow configuration/deployment assets,
   replacement CI/docs, Git metadata, and the four legal/history files. Inherited
   `examples/` and `.github/` are not standalone assets; replace required CI
   rather than dropping validation coverage. Then remove the legacy application,
   UI, assets, scripts, provider integrations, documentation, Compose variants,
   and inherited application-specific root files.
2. Retain and rename the Convi-Flow package, tests, examples, deployment assets,
   license, notice, and Git metadata. Replace `Dockerfile.conviflow` and
   `docker-compose.conviflow.yml` with the canonical `Dockerfile` and
   `docker-compose.yml`; remove the `conviflow` profile gate only after the
   deployment configuration is ready, while keeping startup fail-closed by
   default in source examples.
3. Replace all project instructions with Convi-Flow instructions, including
   `AGENTS.md`, README, contribution/deployment guides, examples, and CI metadata.
   Remove the legacy upstream remote after history and attribution are confirmed.
4. Add `Developed By Ernest Manamela` to every retained text file. Validate this
   mechanically over tracked files after cleanup, excluding `.git/` and local
   `data/`/`secrets/`: exact credit in text, `developed_by` in JSON, and metadata
   or an adjacent manifest for binaries. Scan for inherited branding and legacy
   repository identifiers only outside the four legal/history exceptions.
5. Update GitHub repository description, homepage, and topics to Convi-Flow and
   Ernest Manamela. Use the repository URL as the homepage until a real public
   product page exists, unless the user selects the planned hostname. Verify
   public metadata after updating.
6. Record the pre-cleanup baseline, then run all retained Convi-Flow tests plus
   syntax, Compose/config, secret, link, and branding checks. Document inherited
   failures rather than waiving them; deleted legacy tests are not post-cleanup
   requirements. Exact commands will be included in the implementation plan and
   final evidence.

## Deployment and qualification

The user has authorized completion of the remaining deployment work. Each live
change still requires a backup, a specific rollback path, and verification before
proceeding.

1. **Preflight:** record the actual FreeSWITCH/FusionPBX/VoiceStudio/nginx/Docker
   state without printing credentials. Confirm the target revision, available
   build dependencies, secret-variable provisioning, and free ports.
2. **Media module:** use a license-verified, FreeSWITCH-1.11.4-compatible media
   module. The previously reviewed unlicensed candidate artifact cannot be
   installed or redistributed by this project until its licensing is resolved.
   GitHub reports MIT licenses for `lazyboson/mod_audio_fork` and
   `mindigest/mod_audio_fork`. Prefer `mindigest` because its current C source
   accepts Convi-Flow's extended `uuid_audio_fork` arguments and its protocol is
   compatible; `lazyboson` uses a different wire protocol. Pin and validate the
   exact `mindigest` revision, license, protocol, and build before installation.
   If it is incompatible, stop that deployment path and implement or select
   another license-compatible alternative rather than bypassing the boundary.
3. **Convi-Flow runtime:** install from the clean repository with only the
   required ESL, VoiceStudio, LLM, and optional media-auth environment values.
   Keep loopback bindings by default. Enable media forking only after the module
   is installed, loaded, and its protocol verified.
4. **Controlled call path:** install a reviewed test-only FusionPBX route with
   real `${uuid}` metadata, verify STT -> LLM -> TTS, binary and JSON playback,
   hangup markers, failure handling, concurrent calls, and shutdown/restart
   cleanup. Remove or disable the test route after acceptance.
5. **Public routing:** create the DNS A record only if DNS-provider access exists.
   After DNS resolves, obtain and install the certificate, validate the commented
   nginx WSS proxy with `nginx -t`, reload through the normal process, and test
   public `/audio` with authentication. Do not weaken TLS verification.
6. **Evidence and rollback:** keep raw logs, audio, credentials, and caller data
   out of public reports. Record exact changes, validation evidence, remaining
   external blockers, and restoration steps.

## Acceptance criteria

- The current branch contains only Convi-Flow product files and legal notices.
- Every retained text file contains the required Ernest Manamela credit.
- All retained instructions are for Convi-Flow; legacy branding occurs only in the
  four legal/history files and historical Git objects.
- GitHub metadata shows Convi-Flow and Developed By Ernest Manamela.
- The complete local verification suite passes before and after the clean-up.

## Addendum — 2026-12-01: upstream alignment decision

The original phase above is complete (Tasks 1–7 delivered and published at
`main` commit `ccec0a9f`). On 2026-12-01 the project owner made three decisions
that extend this design:

1. **Full Admin UI port (chosen).** Convi-Flow gains an operator Admin UI by
   porting the upstream React + FastAPI console, rebranded to a single
   Convi-Flow identity and wired to Convi-Flow's actual configuration and
   FreeSWITCH integration. Staging follows dependencies: pages whose backend
   capabilities do not exist in the Convi-Flow engine yet are ported when those
   capabilities are built, not before.
2. **The "No inherited Admin UI" non-goal is superseded.** The remainder of the
   non-goals still stands, in particular: no inherited branding anywhere in the
   shipped product, no secrets in Git or logs, no unlicensed third-party code,
   and no production-readiness claims without target evidence.
3. **Everything else from upstream is chosen item by item.** A written gap
   analysis with per-area effort estimates is the input to that choice; see
   `2026-12-01-upstream-feature-gap-analysis.md` beside this document.

Consequences for this specification:

- The standalone-identity requirement is unchanged: a ported UI must read as
  Convi-Flow only (no inherited product names, imagery, or instructions).
- The security invariants are unchanged: the UI binds loopback by default, any
  public exposure goes through the reviewed authenticated proxy path, secrets
  remain environment-variable names, and destructive container/rollback actions
  keep explicit approval gates.
- The gap analysis is a planning document, not evidence of implementation; each
  area it lists needs its own tests, review, and gated delivery.

- Live completion is claimed only for stages actually executed and verified;
  licensing, DNS access, provider credentials, or missing host dependencies must
  be reported as concrete blockers rather than simulated.
