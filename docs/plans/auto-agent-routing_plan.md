# Plan: AURA picks the agent for every prompt, and runs several when one is not enough

## Goal
The owner asked on 2026-12-14: "Make a most intelligent routing system for the users' prompts to
its agent, and enable the multi-agents turns, so just the user send the prompt and the system detect
the most related agent/persona for this task/prompt and make it run on it, and if the task/prompt
needs more than agents to achieve the task, run multi-agents turn for the task. No more the user
need to select the agent/persona."

## How it works today (main at c76155b)
- The app keeps one app-wide persona (`activeAgentIdProvider`, default `orchestrator`, memory only)
  chosen in a bottom-sheet picker (`persona_picker.dart`) shown in the phone header, the wide-window
  header and the sessions drawer. It is sent as `"agent"` on every `/api/v3/chat/stream` body
  (`sse_agent_client.dart:228`). The composer hint names it, each answer carries a persona badge,
  and a banner shows when the server answered with another persona (`resolved_agent`).
- The server resolves the id (`AgentRegistry.resolve`, falling back to `orchestrator` when the
  caller lacks a persona's capability), or a custom agent on its base persona (`v3.to_turn`).
- Nine built-ins (`agents/registry.py`): orchestrator, task_planner, finance_advisor,
  health_companion, research_agent, coding_agent, decision_agent, analyst, engineer. Engineer and
  analyst are Engineer work (ADR-058, ADR-071): their own capability, consent and provider fence.
- One persona can already ask another for help: `delegate_to_agent` (orchestrator only, one hop,
  grants intersected, structured handoff ADR-040). Nothing chooses a persona for the person.
- ADR-076 already decides a skill per turn with a short model call over a word-scored shortlist,
  falling back to the word match, and shows it as a live `skill` step. The router reuses that shape.
- Build screens, cloud sessions and the desktop IDE's Agent panel pin `engineer` and stay so.

## User decisions (do not re-ask)

The owner approved this plan ("Build it") on 2026-12-14 at 23:14 UTC.
1. **The app sends `"agent": "auto"` from every chat screen**, and the picker leaves the phone header,
   the wide-window header and the drawer. The server picks. An explicit persona id still works on the
   API, so older app versions and service keys behave as before; the API default stays `orchestrator`.
2. **Which agents the router may choose:** orchestrator, task_planner, research_agent, coding_agent,
   decision_agent, finance_advisor, health_companion, and the person's own custom agents (by their
   name and description). Engineer and analyst are **not** auto-chosen in chat: they act on files,
   need the Engineer consent and send content to the Engineer's provider, so they stay on the Build,
   project and IDE screens. A coding question in chat goes to the Coding Agent.
3. **How it decides:** a short model call (temperature 0, a few dozen output tokens, hard timeout)
   over the candidates' names and descriptions, answering one lead agent, or a lead plus up to two
   helpers each with a one-line subtask. On a timeout, failure or unreadable answer, a keyword
   scorer decides, and below its threshold the turn goes to the orchestrator. A short follow-up
   ("and next week?") stays with the agent that answered the previous message (the app sends
   `previous_agent`), unless the new message clearly belongs to another.
4. **A multi-agent turn:** helpers run first, one after another, each as its own sub-turn through
   the kernel (the same path and grant rules as `delegate_to_agent`: grants intersected, taint
   inherited, no session). Helpers are **read-only**: they look things up and analyse; they change
   nothing. The lead agent then answers the person with the helpers' results handed to it as fenced
   context (DATA channel, like a handoff), and only the lead may propose or make changes, with the
   usual confirmations. At most 3 agents in one turn; a helper that fails is reported and the lead
   answers without it.
5. **What the person sees, live:** a `route` step ("Research Agent will answer" or "Research Agent
   and Finance Advisor will work on this"), then one step per helper with its name and status, then
   the answer streaming. The answer's badge names the lead, with "+ helpers" for a team turn. The
   "answered by another persona" banner goes for auto turns.
6. **Cost:** one turn counts as one message on the plan. Helpers' tokens count toward the person's
   token allowance, as a delegated sub-turn's already do.
7. **Settings:** `AURA_AGENT_ROUTING=model|words|off` (default `model`; `off` sends `auto` to the
   orchestrator), `AURA_AGENT_ROUTING_TIMEOUT_S` (default 6), `AURA_AGENT_ROUTING_MAX_AGENTS`
   (default 3, 1 turns team turns off), `AURA_AGENT_ROUTING_HELPER_DEADLINE_S` (default 120).

## Backend (`aura_backend/aura_core`)
- `agents/routing.py` (new, engine): `AgentRouter` with `RouteCandidate`, `RouteDecision`
  (lead, helpers with subtasks, method: `model|words|sticky|fallback|explicit`), keyword scorer,
  model prompt and strict JSON parsing. Imports only domain and ports, like `skills/matcher.py`.
- Persona descriptions for routing: a `routing_hint` on `AgentSpec` (data, one line each).
- `kernel/team.py` (new): runs helper sub-turns (child `TurnRequest` built the way
  `delegate_to_agent` builds one, read-only grant, deadline) and renders their results as one fenced
  `CallerContext` for the lead.
- `kernel/kernel.py`: when `request.agent == "auto"` and not a resume or delegated turn, route before
  the persona is resolved; stream `route` and `agent` steps; carry `route` into `TurnResult` and the
  `done` frame. A resumed confirmation keeps the agent it was held for.
- `api/v3.py`: accept `"auto"` and `previous_agent` on `/chat` and `/chat/stream` (additive);
  custom-agent candidates read under the caller's ownership; `/chat` response and `done` frame gain
  `route` (`{method, lead, agents: [{id, name, role, status}]}`); `resolved_agent` stays.
- `config/settings.py`: the four settings above. `container.py`: wire the router after the LLM router.
- Metrics: `aura_agent_routes_total{agent, method, team}`.
- ADR-079 "Automatic agent routing and team turns".
- Tests: routing parse and fallbacks, sticky follow-up, candidates exclude Engineer and analyst and
  personas the caller cannot use, custom agents as candidates, team turn order and read-only helpers,
  helper failure, stream frames, `/chat` response shape, explicit agent unchanged.

## App (`aura_client`, phone, web and desktop chat)
- `activeAgentIdProvider` default `auto`; chat sends `agent: auto` and `previous_agent`.
- Remove `PersonaChip` from `chat_header.dart` (both widths) and `chat_sidebar.dart`; composer hint
  becomes "Ask AURA anything" (en/ar). The Engineer bar still follows a pinned `engineer` (the Agent
  panel); automatic routing never picks the Engineer, so nothing else changes there.
- `previous_agent` is read from the chat's latest reply (its route's lead, else `resolved_agent`)
  and handed to the stream client through a one-send provider, like the Remote Control relay.
- `TurnMeta` reads `route`; a helper step's detail is its task; `StepLogPanel` shows `route` and `agent` steps
  with their own icons; the bubble badge names the lead and helpers; the mismatch banner is shown
  only for an explicit persona.
- Retry and approval resends keep the persona the held turn ran as (unchanged).
- Agent panel, Build screens, cloud sessions: unchanged (Engineer pinned).
- l10n keys (en, ar): route and helper step labels, team badge, new composer hint.
- Tests: request body, header without the chip, step panel rendering, badge, banner rule; update the
  picker tests that no longer apply.

## Console
No change: it lists no chat agents.

## Contract (additive)
- Request: `agent` accepts `"auto"`; new optional `previous_agent`.
- Response / `done` frame: new `route` object; `step` frames of kind `route` and `agent` with
  `detail.agent`. Older apps ignore unknown step kinds and fields.

## Rollout
One PR, backend and app together. The backend accepts `auto` before any app sends it, so merge order
inside the PR does not matter; an app on the old version keeps sending explicit personas.

## Verification
- `pytest` (aura_core suite), `pytest tests/architecture -q`, legacy `unittest` where touched.
- `flutter analyze` and `flutter test` with the pinned SDK.
- GitHub checks on the draft PR.
- Manual test after deploy (owner): a plain question, a money question, a research question, a
  follow-up, a two-part question that needs two agents, Arabic prompt, a custom agent's topic.

## Out of scope
Auto-routing into the Engineer or analyst from chat; parallel helpers; more than one hop of
delegation; console screens for routing statistics.
