# ADR-057 — The planning gate matches intent with bilingual patterns, not a classifier

**Status:** Accepted · **Date:** 2026-11-30 · **Related:** ADR-006 (no plan, no tool), audit A2
(`docs/reports/agent-architecture-audit-2026-11-21/`)

## Context

Without a plan no tool runs (ADR-006), so `PlanningEngine.needs_plan` decides whether a turn can
act at all. The audit found it recognised too little: short direct reads ("what tasks do I have
today?"), many Arabic imperatives, and agreement with an offered action ("نعم أضفها").

## Options compared

| | Patterns (`tools/personal_os.py`, `planning/engine.py`) | Lightweight classifier call when tools are offered |
|---|---|---|
| Latency | none | one extra generation on every turn that offers tools; the self-hosted provider decodes at 5–10 tokens/s |
| Cost | none | a generation per turn, including the large majority that need no tool |
| Reliability | deterministic, same answer every run | model-dependent; a 3B CPU model is the weakest link in a gate that fails closed |
| Testability | offline unit tests, exact | needs a model or a fake that proves nothing about the real one |
| Coverage | only phrasings someone wrote down | generalises, but unpredictably |
| Safety | fires only when the matching tool is offered | same |

## Decision

Keep deterministic patterns. Every pattern is gated on the matching tool actually being offered
(`matching_personal_os_tool`, `matching_record_tool`), so a persona without record tools, or an
ordinary question, never pays for a planning generation. Coverage is pinned by tests: five Arabic
imperatives per `propose_*` tool, short reads for the three record personas, and follow-ups
(`tests/unit/test_planning_gate_acceptance.py`).

Ambiguous words are handled narrowly on purpose: a purchase only counts as an expense with an
amount and a currency, and "أضف" (also cooking and shopping language) only counts as a health log
with an unambiguous noun. A false positive costs one planning generation; a false negative is an
action that silently does not happen, which the claim check (`kernel/claims.py`) then has to catch.

## Consequences

- A phrasing nobody wrote down still misses. The claim check is the backstop, and
  `unbacked_action_claim` makes the miss visible in telemetry.
- Revisit a classifier only if misses show up in `unbacked_action_claim` counts, and only behind
  the same tool-offered gate, as a fallback after the patterns say no.
