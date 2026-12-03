# AURA Assurance: engineering report (2026-12-03)

Branch `Anas/aura-assurance-testing-platform-c36bc1`, local commits only (nothing pushed).

**Release readiness: NOT READY.** The platform runs and has found real problems, but several
required suites have failures or no evidence, and the gated promotion path has never executed.
The brief is not complete: signed-in mobile and desktop journeys are not built.

## 1. Architecture

- `scripts/aura-test.py` (`.sh`), `scripts/verify-release.sh`: one command, 16 profiles, 38 suites.
- `qa/aura_assurance/`: registry, runner (host and container, disposable stack, timeouts, retry as
  flaky), result parsers, redaction, target allowlist, fail-closed gate, waivers, HTML/JSON/JUnit/
  summary reports. Standard library only.
- `qa/stack/`: Compose stack built from the production Dockerfile (Postgres, Redis, Qdrant,
  migrate, gateway, worker, beat), plus profiles for fuzzing/load, an inference outage and an AI
  network with no outbound route. Secrets are generated per run.
- Existing tests are wrapped, not replaced. Production code changed only for the defects in §6.

## 2. Files

New: `qa/`, `aura_admin/live/`, `scripts/aura-test.*`, `scripts/verify-release.sh`,
`.github/workflows/assurance-{pr,release,nightly}.yml`, `deploy/scripts/promote-image.sh`,
`docs/testing/coverage-matrix.md`, `docs/deployment/assurance-cutover.md`, this report.
Modified: `aura_backend/aura_core/memory/session.py`, four backend tests, the control-plane deploy
workflow, `docs/guides/api-reachability.md`, two npm lockfiles, `.gitignore`.
`git diff --stat main...HEAD` lists them all.

## 3. Tools and versions

| Tool | Version | State |
|---|---|---|
| Python | 3.14.4 host, 3.11 in containers | used |
| Docker | 29.6.2 | used |
| Node / Dart | 24.14.1 / 3.12.2 | used |
| pytest | 9.2.0 (backend lock) | used |
| Schemathesis | 4.34.4 | ran once, see §7 |
| pip-audit | 2.10.1 | used |
| k6 | `grafana/k6` pinned by digest | used |
| OWASP ZAP | `ghcr.io/zaproxy/zaproxy:stable` (not yet pinned) | scan did not complete |
| DeepEval | 4.3.7, hash-locked | **never run** |
| Promptfoo | 0.126.0, lockfile | **never run** |
| Ollama models | `qwen2.5:3b-instruct-q4_K_M`, `nomic-embed-text` | downloaded, **never used** |
| Playwright | project version | mock console suite 123/123; live suite not run locally |
| Maestro | not installed | no flows written |

## 4. Coverage

`docs/testing/coverage-matrix.md`, generated and checked by the platform's own tests. It records
which tests exist, not that they pass.

## 5. Execution results

All local, Windows host, Linux containers. The runs were made over the day on successive commits;
no single `--profile full` or `release` run exists.

| Suite | Result |
|---|---|
| backend-pytest (sharded, 88% aura_core coverage, floor 82) | 2 failed of 13,110; both fixed and re-verified alone, suite not rerun whole |
| backend-architecture | 491/492 (the same stale-matrix test, fixed) |
| backend-legacy | 109 passed, 40 skipped |
| backend-security | 665/665 |
| backend-eval-gate, deployment-contract | pass; 231/231 |
| backend-postgres (real Postgres, includes migration round trip) | 223/223 |
| backend-legacy-integration | 40/40 |
| infrastructure (Postgres, Redis, Qdrant, Celery, beat) | 6/6 |
| api-journeys (auth, RBAC, cross-user, streaming, idempotency, rate limit) | 29/29 |
| deployment-image | 4/4 |
| hostd-test | 613 passed, 2 skipped |
| admin-static, broker-test, secret-scan, tracked-artifacts | pass |
| python-audit | 153/153 packages, no known vulnerability |
| npm-audit | failed on the first runs; re-run after the upgrades in §6: no advisories |
| resilience-drills | 23/25: see §7 |
| k6-load / k6-burst | **fail**: 2/4 and 0/3 thresholds, see §7 |
| api-contract | **no valid evidence**, see §7 |
| client-analyze / client-test | pass; 1,686 passed, 5 skipped |
| orchestrator's own tests | 32/32 |

## 6. Defects found and fixed

1. **Security.** `EpisodicMemory.compact()` dropped the taint mark, so after a context-pressure
   compaction side-effecting tools were no longer held for confirmation. Tests failed before the
   fix and pass after.
2. A control-plane rollback verified the wrong commit. Pinned by a test.
3. `main`'s Backend CI was already failing on two tests (plans field, stale reachability matrix).
4. Three **critical** npm advisories (`next`, `cross-spawn`, `websocket-driver`) cleared with
   non-breaking updates.
5. Five **high** npm advisories cleared. The operator console moved from Next 15 to **Next 16.5**
   (patched `postcss`); `eslint-config-next` stays on 15, and `middleware.ts` still works but Next
   16 deprecates it in favour of `proxy.ts`. At the repository root, `@grpc/grpc-js` is overridden
   to 1.14.x, because current `firebase` releases still ask for the vulnerable 1.9 line; no code
   in this repository imports that root package. Console on Windows: type check, lint, build and
   123/123 mock e2e passed. The container image was not built locally.

Mistakes in the new tests, corrected: stream frames carry `text`; an empty session answers 404; an
unknown agent name falls back by design; the fuzzer deleted its own user.

## 7. Outstanding

**Confirmed, needs your decision**
- `/health/ready` answers healthy with **Postgres stopped** and with **Redis stopped**. It checks
  providers, the knowledge index and the schema, and a failing schema probe does not gate. Changing
  what evicts a gateway is a design decision.

**Observed, cause not established**
- Under 35 virtual users, 10% of requests failed (277 of 2,728) and 28% of streams did not finish,
  answered quickly (p95 112 ms). The script now records status codes; not rerun. One unverified
  possibility is a per-plan message quota.
- Burst to 40 requests/s: p95 16 s, 7% failures. Thresholds were set before any baseline and are
  not calibrated.
- With Redis stopped, chat took 21 s to answer.
- Session checkpoints carry no taint mark.

**No evidence**
- API fuzzing: the run was hollow (156 of 166 operations refused after the fuzzer deleted its
  user; the 5 "server errors" were intentional 503s). Exclusions fixed, not rerun.
- ZAP, console live and mock Playwright, AI evaluation, red team, k6 stress and soak: not run.
- GitHub Actions: none of the new workflows has run. `deploy/scripts/promote-image.sh` has never run.

**Not built**
- Signed-in Android, desktop and iOS journeys (needs an Auth-emulator test build and semantic
  identifiers).
- ASVS 5.0 / AISVS 1.0 requirement mapping; container image scanning; shadow-model comparison in
  the lab; committed AI baseline.
- Railway staging environment and any cutover. Production still deploys ungated.

**Environment**
- This machine cannot hold the full stack safely: `C:` fell to 0.2 GB twice (page file growth), the
  second time during the ZAP scan. Docker is stopped.
- `verify-engineer-workspaces.sh` needs an isolated Linux host.
- Windows needed workarounds now built in: source copied to a volume, sharded test runs, fsync off
  on the disposable database.

## 8. CI/CD changes

- `assurance-pr.yml`: stack, API/security and live-console jobs with one `assurance-gate` check.
- `assurance-release.yml`: build the backend image once, test that digest, optional staging, then
  `production` approval and promotion of the same digest. **Off** until repository variables are set.
- `assurance-nightly.yml`: everything.
- `control-plane-deploy.yml`: rollback fix; stops auto-shipping once promotion is enabled.
- Limits: only the backend image is promoted. Web app, console, VPS and HF Space still build per
  target. As written, the release gate blocks until the unbuilt journeys exist or are waived.

## 9. Commands

```bash
python scripts/aura-test.py --profile unit
```

Replace `unit` with `integration`, `api`, `ai`, `redteam`, `web`, `mobile`, `desktop`, `host`,
`security`, `performance`, `resilience`, `deployment`, `release`, `full` or `nightly`. `--list`
shows what a profile would run. Before `ai`/`redteam`: `python qa/ai_evaluation/pull_models.py`.
Details: `qa/README.md`.

## 10. Release-readiness assessment

**Do not rely on this platform to authorise a release yet, and do not enable promotion yet.**
Order of work: (1) let a PR run the new workflows on GitHub's runners, which have the memory this
machine lacks, and fix what they find; (2) decide on the readiness probe and the Firebase upgrade;
(3) diagnose the load failures; (4) run AI, red team, ZAP and fuzzing to a first baseline; (5)
build the sign-in test build and mobile journeys, or waive them with a date; (6) follow
`docs/deployment/assurance-cutover.md`.
