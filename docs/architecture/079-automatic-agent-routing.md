# ADR-079 — Automatic agent routing and team turns

**Status:** Proposed 2026-12-14. **Built and TESTED locally** (not yet CI-run, not deployed). ·
**Amends:** ADR-057 (one more short model call before the answer, for routing only) · **Reads
with:** ADR-006 (DATA channel, taint), ADR-030 (data scope), ADR-040 (handoff), ADR-076 (skill
step), ADR-058/071 (Engineer consent and provider fence)

## Context

The owner asked that people stop choosing an agent: AURA should read each prompt, pick the agent
best suited to it, and when a prompt needs more than one agent, run a turn in which several agents
work on it together.

Before this, the app showed a persona picker in the chat header and drawer, and every turn ran as
the persona it named (`orchestrator` by default). Several agents could only meet through
`delegate_to_agent`, which the orchestrator calls on its own judgement, one hop deep.

The owner approved the plan in `docs/plans/auto-agent-routing_plan.md` on 2026-12-14.

## Decision

1. **`agent="auto"`.** The app sends it on every chat turn; the API default stays `orchestrator`, so
   an older app, a service key and every internal caller are unchanged. An explicit persona or
   custom agent id still works as before (the Agent panel and Build screens still name `engineer`).
2. **Candidates** (`agents/routing.py::route_candidates`): the built-in personas with a
   `routing_hint` (orchestrator, task planner, finance, health, research, coding, decision), and the
   caller's own custom agents built on one of them, loaded by the API under the caller's ownership.
   `analyst` and `engineer` have no hint: they need the person's consent and are reached only by
   name, so routing can never start an Engineer turn.
3. **Deciding** (`AgentRouter.choose`, `AURA_AGENT_ROUTING`):
   - **Sticky follow-up:** a message of six words or fewer after an answer from a known agent (the
     app sends `previous_agent`) stays with it, unless its words clearly point at another one. No
     model call.
   - **`model`** (default): one call with the guarded message and each candidate's name and hint,
     answered as JSON `{"lead": n, "helpers": [{"agent": n, "task": "..."}]}`. Temperature 0, 160
     output tokens, `AURA_AGENT_ROUTING_TIMEOUT_S` (default 6), inside the turn's data scope. No
     history, retrieved content or tool output goes into it.
   - **Fallback:** a failure, timeout or unusable answer falls back to a keyword score (English and
     Arabic), lead only, and the route says `words_fallback`. Nothing scoring means the orchestrator.
   - **`words`**: the keyword score alone. **`off`**: the orchestrator answers every `auto` turn.
     A deployment whose only provider is the echo test stand-in uses `words`.
4. **Team turns** (`kernel/team.py`): at most `AURA_AGENT_ROUTING_MAX_AGENTS` (default 3, the lead
   included). Helpers run one after another, before the lead, each as its own kernel sub-turn:
   stateless (only its one-line sub-task, no session), read-only (tools that change nothing, no
   prefix grants, never `delegate_to_agent`), one hop deep (no routing or skill step of its own),
   and as strict as its parent (same user, device, clock, connector sign-ins, routing policy and
   data classification so far). Each has `AURA_AGENT_ROUTING_HELPER_DEADLINE_S` (default 120); one
   that fails or runs out of time is reported and left out.
5. **The lead** answers with each helper's answer as caller evidence: DATA, guarded, fenced with the
   turn's nonce. It **taints the lead turn**, because a helper may have read the open web, so any
   change the lead makes is held for the person's confirmation, as on any tainted turn. Only the
   lead can change anything.
6. **Where routing sits:** after the input guards and the image step, before the skill step, so the
   skill step sees the chosen agent. A resumed (approved) turn keeps the agent it was held under; a
   delegated turn is never routed.
7. **What the person sees:** a `route` step ("Finance Advisor answers, with help from Health
   Companion"), one `agent` step per helper (running, then finished or left out), then the answer.
   The `done` frame and `POST /chat` carry `route: {method, lead, agents: [{id, name, role, status,
   task?}]}`; `resolved_agent` is the lead.
8. **Cost:** one message per turn, as before. Helpers' tokens count toward the person's monthly
   allowance through the same meter.
9. **Metric:** `aura_agent_routes_total{agent, method, team}`.

## Consequences

- Every chat turn on the new app makes one more short model call (skipped for sticky follow-ups),
  up to the routing timeout. A team turn takes as long as its helpers plus the lead.
- A team turn's writes always ask for confirmation, even where the same request to the single right
  persona would not. That is the safe default; it can be revisited if it proves noisy.
- A custom agent's description now matters: it is what the router reads.
- The persona picker is gone from the chat; people who want a particular custom agent rely on its
  name and description being clear.
