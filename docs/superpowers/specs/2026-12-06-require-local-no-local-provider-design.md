# `require_local` with no local provider: design

Approved by the owner on 2026-12-06 (approach A below).

## Problem

`POST /api/v3/chat` with `require_local: true`, on a deployment with no local provider, answered
`503 all_providers_failed`, `retryable: true`, empty `details`. A retry can never succeed.

Found while reproducing it: `POST /chat` also answered `retryable: true` for
`capability_unavailable`, because it derived the field from the status code. The Flame runbook,
the error class and the stream route all say that case is not retryable.

## Approaches

| | What the caller gets | Trade-off |
| --- | --- | --- |
| **A (chosen)** | `503 capability_unavailable`, `retryable: false`, `details.reason: "no_local_provider"` | Flame still sees a 503 and its runbook already covers the code. The Flutter notice for this code is generic. |
| B | `422 validation_error` before the turn starts | Matches the preferences route, but takes away the 503 Flame falls back on and blames the request for a deployment fact. |
| C | `503 all_providers_failed`, `retryable: false` | Same code sometimes retryable and sometimes not; the app would still offer Retry. |

## Rules

- "No local provider" is a fact of configuration: no configured provider that can generate is
  marked local. Health is not part of it: a local provider that is down stays
  `all_providers_failed`, retryable.
- `require_local` still refuses every non-local provider.
- The router decides, so `/chat`, `/chat/stream` and background callers agree.
- A pinned model keeps its own answer (`model_unavailable`).
- `POST /chat` returns `retryable: false` for every `capability_unavailable`, and carries
  `details.reason` when there is one.
- Out of scope: a local provider that exists but cannot take a particular request (window, tools,
  JSON mode); the Flutter notice text; `qa/contracts/schemathesis_hooks.py` (unchanged, so this
  answer would still fail the fuzzer).

## Plan

1. Failing tests in `aura_backend/tests/unit/test_require_local_without_local_provider.py`:
   router, `POST /chat`, `/chat/stream`, the down-local-provider and pinned cases, and the
   sensitive-content `retryable` on `POST /chat`.
2. `llm/router.py`: `_exhausted` takes the new fact and raises `CapabilityUnavailableError`;
   `domain/errors.py` docstring says so.
3. `kernel/kernel.py` (`_error_result`) passes `reason` on; `api/v3.py` sets `retryable: false`
   for `capability_unavailable`.
4. `docs/guides/api-reference.md` and `docs/guides/flame-integration-runbook.md`.
