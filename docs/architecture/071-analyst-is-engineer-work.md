# ADR-071: the analyst's project turns are Engineer work, and route with the Engineer

Status: Proposed (built and tested on the in-memory substrate; production already holds the
provider settings it relies on)

## Problem

The owner asked for Engineer tasks to run on the Claude provider instead of the Hugging Face models
(2026-12-01). Production was already configured for that:

- `AURA_PROVIDER_CLAUDE1_MAX_DATA_CLASSIFICATION=sensitive`: Claude may read private content.
- `AURA_PROVIDER_CLAUDE1_WORKLOADS=engineer`: only Engineer work.
- `AURA_PROVIDER_CLAUDE1_POOLS=coder`.

Yet a project failed before the Engineer was reached. The **analyst**, which plans every project
(ADR-061) and reads its attached files, ran as `interactive`, and the `engineer` fence kept it off
Claude. An attached file makes a turn `sensitive`. The other healthy provider (`hosted1`) stops at
`internal`, and the self-hosted Space (`hfspace`) was paused. So the analyst task failed with
`capability_unavailable`.

## Decision

`workload_class_for_turn` treats the `analyst` persona as `engineer` work, as it does the
Engineer. Its turns therefore:

- **go where the Engineer's go:** a provider fenced to `engineer` (the Claude slot) admits them,
  and they prefer the `coder` pool;
- **start `sensitive`,** as an Engineer turn does;
- **need the Engineer consent.** The consent is keyed on this same workload because these turns
  can reach a third party (D-03, ADR-033), and the analyst's now can. The app asks for it before
  submitting a project, approving a plan or asking for changes, with the sheet chat already uses,
  instead of failing with `403 consent_required`.

Ordinary Copilot chat stays `interactive`, so the Claude fence still keeps it off Anthropic. The
analyst's own turns do not use a plan's complexity rating: `high` still moves only the Engineer's
build to the `reasoning` pool (D-3).

No production setting changes. If the self-hosted Space comes back, Engineer and analyst turns still
prefer Claude: it is the `coder` pool's provider and the highest quality tier under `quality_first`.
They would fall back to the Space only if Claude failed.

## Consequences

- **Consent before planning.** A person who has not accepted the Engineer notice is asked for it
  when submitting a project, not only when the Engineer starts.
- **The agents list** reports the analyst `servable` only where a provider may receive sensitive
  content, as for the Engineer.

## Not shown

No analyst or Engineer task has yet been run against the deployed Claude slot after this change.
