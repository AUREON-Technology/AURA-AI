# ADR-058 — Persona-bound capabilities, and what a persona's tool grant promises

**Status:** Accepted · **Date:** 2026-11-30 · **Related:** ADR-006, ADR-011, audit 2026-11-21

## Context

Two things the agent audit found about tool reach:

1. **The Orchestrator could use the Engineer's tools.** Its grant is `allowed_tools=None`
   ("unrestricted beyond the caller's capabilities"), so a caller holding `engineer_agent` saw
   94 tools on an Orchestrator turn, including `edit_file`, `delete_file`, `git_*` and `docker_*`.
   That turn's workload is `interactive`, not `engineer`, so none of the Engineer's controls ran:
   the Anthropic consent check (`_require_engineer_consent` keys on the resolved persona's
   workload), the ENGINEER workload class, the `engineer` memory scope, and the 960 s loop with a
   216-call tool budget (an Orchestrator turn gets a 180 s deadline and a single pass).
2. **A grant is not what is available.** `research_agent` is granted `fetch_url` and `web_search`,
   which exist only when a deployment opts in. `GET /api/v3/agents` published the grant, so a
   client was told a persona could use tools the turn would refuse.

## Options for (1)

| | A. Withhold the Engineer's tools from other personas | B. Allow them, applying all Engineer controls |
|---|---|---|
| Consent | enforced: the Engineer persona is the only way in | impossible to apply in time: consent and workload are fixed at turn start, before any tool is chosen, so a turn already running cannot be re-classed as ENGINEER |
| Budgets, memory scope | unchanged | the Orchestrator would need the Engineer's loop, budget and scope, i.e. become an Engineer |
| Delegation | still works: `delegate_to_agent` to `engineer` runs a sub-turn that *is* the Engineer, so consent and workload are checked | n/a |
| Behaviour change | an Engineer-capable caller loses these tools on Orchestrator turns, which was never the intended route | none visible |
| Blast radius of a mistake | a missing tool | code and command output reaching a provider without the consent that covers it |

## Decision

**A.** `domain/tools.py` defines `PERSONA_BOUND_CAPABILITIES` (today `engineer_agent`). A tool gated
by one is reachable only by a persona that itself requires the capability. Enforced at both
points: the kernel does not advertise such tools (`_tool_declarations`), and `ToolPolicy.evaluate`
refuses the call (`capability_bound_to_persona`) from `ToolContext.withheld_capabilities`, which the
kernel sets from the resolved persona. The Engineer withholds nothing. The rule is universal
(every persona, not only the Orchestrator) so a future persona that is granted an Engineer tool by
name does not reopen the hole.

For (2), `CONDITIONAL_TOOLS` (`agents/registry.py`) classifies every granted tool that a default
container does not register, with the setting that registers it. `GET /api/v3/agents` returns
`available_tools` (registered, permitted for this caller, within the persona's risk ceiling and
not withheld), makes `allowed_tools` the same list for restricted personas, and adds
`unavailable_tools` with a reason (`not_registered` plus the condition, or `not_permitted`).

`research_agent`'s ceiling is `PERSONAL`: every tool it can be granted, with all opt-ins on, is
`PERSONAL` or lower (`fetch_url` and `web_search` are `PUBLIC`). The earlier `CONFIDENTIAL` rested on
a wrong comment. `RISK_CEILING_WAIVERS` records the one deliberate exception (the Orchestrator).

## Tests

`tests/unit/test_agent_tool_integrity.py`: every granted tool is registered or classified; the
table has no stale or misspelt entries; each documented condition really registers its tool;
`/agents` advertises only usable tools; ceilings cover their tools and are exact or waived; the
Orchestrator is neither advertised nor allowed Engineer tools, while the Engineer is.

## Consequences

- An owner who used Engineer tools through the Orchestrator now has to select Engineer (or
  delegate). That is the intended route; the consent notice is what made it safe.
- A new tool that a persona is granted must be registered by default or added to
  `CONDITIONAL_TOOLS`, or the test fails.
- Delegated *write* sub-turns that need the person's confirmation remain unsupported
  (`delegate_to_agent` refuses them); this ADR does not change that.
