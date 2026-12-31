# AURA Assurance

One command tests AURA, collects evidence and decides whether a release may go out.

```bash
python scripts/aura-test.py --profile full            # or ./scripts/aura-test.sh --profile full
python scripts/aura-test.py --profile api --list      # what would run, and what is missing
python scripts/aura-test.py --profile full --suite api-journeys --keep-stack
python scripts/aura-test.py --profile unit --component backend --jobs 4
```

Profiles: `unit`, `integration`, `api`, `ai`, `redteam`, `web`, `mobile`, `desktop`, `host`,
`security`, `performance`, `resilience`, `deployment`, `release`, `full`, `nightly`.
Options: `--suite` (repeatable), `--component backend|client|admin|hostd|broker|platform|deploy`,
`--env local|ci|staging`, `--timeout-scale`, `--jobs`, `--keep-stack`, `--out`, `--image-digest`.

Exit codes: `0` gate passed, `1` blocked, `2` usage or configuration error.

## What you need

Python 3.11+ for the orchestrator (standard library only). Each suite names what else it needs,
and reports `not_run` when it is missing: Docker (most suites), Flutter and Dart, Node 22.

Before the AI and red-team profiles, once, with network: `python qa/ai_evaluation/pull_models.py`.
Everything after that runs on a Docker `internal` network, which `ai-egress` proves.

## Reports

`qa/reports/runs/<run id>/`: `report.html`, `report.json`, `junit.xml`, `summary.md`, and per
suite the command, output and tool artifacts. Secrets and real e-mail addresses are redacted.
A finding is **confirmed** only when a deterministic check failed. Flaky tests, model judges,
ZAP alerts and generated attacks are **suspected**. Suggested causes are labelled hypotheses.

## Release gate

`qa/config/gate.toml`. Blocks on any critical or high failure, and equally on a required suite of
that severity that did not run, skipped everything or collected nothing. A pass on retry is
`flaky`, which blocks when critical. The one exception is `[not_set_up]` in `gate.toml`: suites
nothing can run yet, which the `nightly` profile reports as warnings while their prerequisite is
missing. `release` and `full` ignore that list, so a release still needs every one of them. `./scripts/verify-release.sh <report.json> <sha> [digest]`
authorises a deployment only for an unfiltered `release`/`full` run of exactly that commit and
image, on a clean tree.

Waivers go in `qa/config/waivers.toml` with reviewer, justification and expiry (30 days at most),
by a reviewer listed in `gate.toml`. That list ships empty. An expired waiver blocks.

## Adding a suite

Add a `[[suite]]` to `qa/config/suites.toml`. Parsers: `exit`, `junit`, `unittest`, `dart-json`,
or `assurance` (write `result.json` with `tests[]` and `metrics{}`). Never point a suite at a
production host: `aura_assurance/targets.py` allows only local, stack and declared staging hosts.

Coverage by feature: `docs/testing/coverage-matrix.md`.
