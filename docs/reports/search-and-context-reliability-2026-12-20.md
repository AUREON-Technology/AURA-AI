# Search and context reliability — root cause, fixes, and how to verify (2026-12-20)

> **Status:** code changed and tested locally; **not deployed, not verified in production.**
> Every "confirmed" below means *reproduced by running the repository's real code*, never "seen in
> production". What needs production evidence is listed separately in §3 and §9.
>
> Branch `anas/kind-hopper-minbse`. Follows PR #585 (merged), which fixed part of both problems.
> الشرح بالعربي موجود في كل قسم تحت عنوان **«بالعربي»**.

## 1. The two problems

A real AURA chat (session `session_1797521242366`, in Arabic):

| Turn | Message | AURA's answer |
|---|---|---|
| 1 | ما سعر الذهب الرسمي اليوم | Searched and answered: 3,685.10 USD per ounce |
| 2 | كم سعر جرام الذهب عيار 21 | "I have no current data" |
| 3 | ابحث عن سعره بالجنية المصري | "I have no current data" |
| 4 | الاونصة كم جرام | 31.1035 g (correct) |
| 5 | كم سعر الدولار اليوم بالجنية المصري | "I have no current data" |
| 6 | ابحث عن السعر | "I cannot access live rates" |
| 7 | ابحث في احدي هذه المواقع عن سعر الدولار الرسمي… | Searched and answered: 54.10 EGP |
| 8 | الأحسن احسب سعر جرام الذهب مقابل الجنية | "I have no gold price", then computed from an **invented** 1,950 USD example |

* **Problem A — search does not run by itself.** It worked on turns 1 and 7 and failed on 2, 3, 5, 6.
* **Problem B — context is lost.** Turn 8 knew the dollar rate from turn 7 (two messages back) but not the
  ounce price from turn 1 (fourteen messages back).

### بالعربي

الشات ده فيه مشكلتين مختلفتين. الأولى إن البحث بيشتغل أحياناً ومش بيشتغل أحياناً من غير ما تقول «ابحث».
التانية إن AURA فاكر آخر رسالتين بس، وبينسى أول رسالة. المشكلتين مرتبطين بس سببهم مختلف، فبنشرحهم
لوحدهم.

## 2. How a turn works (the parts that matter here)

```
client ──► POST /chat (agent="auto", previous_agent=<last lead>)
            │
            ▼
   1  AgentRouter.choose()        agents/routing.py       who answers, who helps
            │   (helper agents run first, one by one, each with its own deadline)
            ▼
   2  load session history        memory/session.py       last messages + summary + anchors
            │
            ▼
   3  needs_plan()                planning/engine.py      does this message get a planner call?
            │
            ▼
   4  PlanningEngine.plan()       planning/engine.py      model writes steps; engine validates
            │
            ▼
   5  ExecutionEngine             execution/engine.py     runs tool steps (web_search …),
            │                                             retries transient failures (bounded)
            ▼
   6  ContextEngine.assemble()    context/engine.py       packs prompt inside the token cap
            │
            ▼
   7  generate answer             llm/router.py           streamed to the client
            │
            ▼  (after `done`)
   8  EpisodicMemory.append()     memory/session.py       store the exchange; fold old messages
                                                          into the summary when the window overflows
```

### بالعربي — مفاهيم لازم تفهمها

* **Context window / token budget:** الموديل مبيشوفش المحادثة كلها، بيشوف «prompt» حجمه محدود بعدد
  tokens. `AURA_LLM_MAX_PROMPT_TOKENS` هو السقف ده. كل حاجة (تعليمات النظام + الذاكرة + التاريخ + سؤالك)
  لازم تتزاحم جواه.
* **Episodic memory:** ذاكرة المحادثة نفسها. بتحتفظ بآخر رسايل حرفياً، وبتلخّص الأقدم في «summary».
* **Summarization:** ضغط الرسايل القديمة في نص قصير بموديل. مفيد، لكنه lossy: الموديل ممكن يسيب رقم.
* **Intent detection:** تخمين هل الرسالة محتاجة إنترنت. عندنا كلمات مفتاحية (`domain/web_intent.py`).
* **Planning:** موديل بيكتب خطوات («ابحث ثم ردّ»). الـ planner هو **الطريق الوحيد** اللي بيشغّل أدوات
  (ADR-006)، فلو الـ planner قرر «ردّ مباشرة» الأداة مش هتشتغل أبداً.
* **Tool routing / agents:** AURA فيه شخصيات (Finance, Research…)، وكل شخصية معاها أدوات معينة.
  اللي بيختار الشخصية هو `AgentRouter`.
* **Fallback:** خطة بديلة بتشتغل لما الأساسية تفشل. لازم تكون deterministic ومحدودة.
* **Timeouts / retries:** كل خطوة ليها حد زمن، وإعادة محاولة محدودة. من غير حد، الخطأ بيتحول لانتظار.
* **Observability:** logs و metrics بتخليك تعرف إيه اللي حصل من غير ما تخمّن.
* **Regression test:** test بيثبّت إن المشكلة اللي اتصلحت مترجعش.

## 3. Root-cause analysis

### Confirmed by running the real code

| ID | Problem | Where | How it was proven |
|---|---|---|---|
| **S1** | `finance_advisor` — whose routing hint says "prices" — holds **no** `web_search` / `fetch_url`. A follow-up of six words or fewer keeps the previous agent *without asking the model*. | `agents/registry.py` (grants), `agents/routing.py::_sticky` | Ran the real `AgentRouter`: turns 2 and 5 → `finance_advisor`, `method=sticky`, `web_search_granted=False`. |
| **S2** | PR #585's planner fallback needs `web_search` among the *persona's* tools, so it never fired for S1. | `planning/engine.py::_web_search_steps` | Read: the guard is `"web_search" in tool_names`. |
| **S3** | The wide keyword gate treats "heat" (`الحرارة`) as a web request. Once a fallback forces a search, that false positive would cost a search on "explain heat vs temperature". | `domain/web_intent.py::_ARABIC` | Found by replaying the chat: turn 9 searched. |
| **C1** | A summariser that returns nothing **deletes** what it was given: `folded` goes up, `summary` becomes `""`. | `memory/session.py::append`, `_summarise` | Ran it: `summary=''`, `folded=4`. |
| **C2** | A provider failure after a good summary cuts that summary out: the fallback keeps only the newest 4000 characters. | `memory/session.py::_fallback_summary` | Ran it: after repeated failures the gold figure was gone, length exactly 4000. |
| **A1** | Research was triggered by **keywords only**. Probed with the real code: "who is the CEO of Twitter", "من هو رئيس وزراء اليابان؟", "what is the newest iPhone", "هل فاز الأهلي؟" → planner not run, answered from model memory. Under `plan_mode=fast` even a keyword request never searched. Nothing recognised an answer like «ليس لديّ بيانات محدثة». | `planning/engine.py::needs_plan`, `planning/modes.py::_by_mode`, `kernel.py` | Ran `needs_plan` / `has_web_intent` on 8 messages; ran `decide_plan` for `fast`. Fixed by §4.7. |
| **C3** | PR #585 closed the **message-count** gap. The **token** gap remained: when the budget cannot show N stored messages, they are in neither the prompt nor a summary — only a "N messages not shown" line. | `context/engine.py::_compress_history` | Read, plus the replayed chat at a tight cap. |

### Plausible, needs production evidence

| ID | Question | What would settle it |
|---|---|---|
| **P1** | Which agent led each turn of the real chat? Turn 1's citation `agent.helper.0` says it was routed with a helper; turn 2 being `sticky` to a lead without web tools is the inference. | The turn's `route` field (`aura.route` telemetry, `done` frame). |
| **P2** | Why the chat "hung". Candidates: helpers run **one after another before the lead** (each up to 120 s); the planner call (up to `AURA_LLM_TIMEOUT_S`); up to two attempts at 15 s on a failing search; and no frame at all while the planner runs (§4.4). | Planner and helper latency in logs; `tool_calls_total`/`tool_duration_seconds` for `web_search`. |
| **P3** | The real `AURA_LLM_MAX_PROMPT_TOKENS` on Railway. It is set; its value is not readable from here. At the 400-token default no real memory fits. | Railway variables (value). |
| **P4** | SearXNG health. Static config is right (`deploy/searxng/settings.yml`: `json` enabled, limiter off, private network, `use_default_settings`), and a deployment shows `SUCCESS` (2026-12-17). Unknown: whether it answers, and whether its default public engines (Google, Bing, DuckDuckGo…) return results from a datacenter address or answer CAPTCHA — `web_search` already reports `unresponsive_engines` in its result, so this is visible in one real call. | One real `GET <AURA_WEB_SEARCH_URL>/search?q=gold+price&format=json` from inside the network; read `count` and `unresponsive_engines`. |

### Checked and found sound

The `web_search` tool itself (`tools/websearch.py`): connect/read timeout, 1 MB body cap, redirects
refused, 403 and non-JSON bodies reported distinctly, no retry of its own. Its existing tests
(`tests/unit/test_web_search_tool.py`) cover timeout, unreachable, oversize, redirect, bad body and empty
results. Failed steps retry only for transient kinds, up to `max_attempts` (2), then replan
(`execution/recovery.py`) — bounded, no retry storm.

### بالعربي — ليه حصل كده؟

1. **أهم سبب للبحث (S1):** الرسالة التانية («كم سعر جرام الذهب عيار 21») 6 كلمات، فالـ router حطها
   عند نفس الشخصية بتاعة الرسالة الأولى (Finance) من غير ما يسأل الموديل. والـ Finance مفيهاش أداة بحث. فمفيش
   حاجة تدور. الرسالة الأولى نجحت لأنها اتوجهت مع مساعد باحث.
2. **ليه PR #585 مكفاش:** الـ fallback اللي ضفناه بيحتاج أداة البحث موجودة عند الشخصية. عند Finance مش موجودة.
3. **الذاكرة:** الـ summary كان بيتعمل بعد 20 رسالة بس والـ prompt بيعرض 4. PR #585 قرّب الرقمين. لكن
   المشكلة الأعمق إن الـ summary نفسه بيضيّع الأرقام: لو الموديل رجّع نص فاضي، الرسايل بتتمسح والـ summary
   بيبقى فاضي (C1). ولو الـ provider وقع، الـ fallback بيقص من الأول فيمسح الـ summary السليم (C2).

## 4. What changed

### 4.1 Routing — a web request never keeps a lead that cannot search

`agents/routing.py`: `RouteCandidate.web` (does the persona's *grant* include a web tool),
`AgentRouter.choose(..., web_available, previous_user)` → `_with_web_help()`.

```python
# a strong web request + a lead without web tools + a web tool registered -> add a research helper
helper = RouteHelper(agent=research_agent,
                     subtask=with_earlier_question(message, previous_user),
                     deadline_s=60.0)
return RouteDecision(lead=decision.lead, helpers=(*decision.helpers, helper),
                     method=decision.method, web_assist=True)
```

* **Before:** Finance (sticky) answers alone → "no data".
* **After:** Finance leads and the Research Agent runs first with the question *and the one before it*, exactly
  the shape turn 1 already had.
* **Why a helper and not a grant:** `registry.py` says broadening a persona's grant is a deliberate decision.
  A helper widens nothing. If you would rather give Finance `web_search` directly, it is one line there —
  an owner decision (§10).
* **Trade-off:** one extra model turn (up to 60 s) on those messages.

### 4.2 Planner — context, and a deterministic fallback

`planning/engine.py`: `follow_up_goal(message, previous_reply, previous_user)` puts the earlier question into the
goal of a short web request ("search for **its** price" now says *what*). `plan()` builds
`web_search → respond` itself when the plan holds no tool step — including when the planner call fails or
times out (`fallback_reason` is cleared because a usable plan exists).

* **Single, deterministic, no duplicates:** only when *no* step is a tool; the planner's own search is never
  doubled (`test_the_planners_own_search_is_not_doubled`).
* **Narrower than the gate (`domain/web_intent.py::has_strong_web_intent`):** forced searches need an explicit
  search verb, a link, or data that changes daily. A bare "today", "now", "site", "another" does not force one.

### 4.3 Honest answers when search did not happen

`kernel/kernel.py::_web_grounding_notes` and `_step_notes`: on the **system** channel (not tool output, ADR-006)
the model is told which of three things is true — *no web evidence reached this turn*, *the search ran and
returned nothing*, or (existing) *a planned step failed*, now with its error kind (`[failed: timeout]`). Each
says: do not state a price as fact, do not say you searched, separate general knowledge from retrieved
figures.

### 4.4 Execution feedback — what was done, and what was tried and removed

Already streamed before this work: a `route` frame ("Finance Advisor answers, with help from Research Agent"),
one frame per helper (running → done / failed / timed out), and one frame per plan step, including
`web_search` with its query. The new web helper therefore shows up as a visible, labelled step; its label is
the first paragraph of its task only.

**Tried and removed:** a `plan` frame around the planner call. CI rejected it: `tests/e2e` pins the stream's step
frames to the plan's own steps, and a strict xfail probes for any extra frame. Emitting it only when the planner
is slow means iterating the planner in a separate task, which loses the contextvars that carry the data
classification (`current_data_scope`) — not acceptable for a UX nicety.

**So the gap remains:** while the planner runs (up to `AURA_LLM_TIMEOUT_S`), the client sees nothing new. The safe
fix is a client-side "thinking" indicator that starts after the route frame and ends at the first step or token.
That is a client change and was not made.

### بالعربي — ليه الـ hang كان بيحس؟

بين ما الـ router يختار الشخصية وبين أول خطوة في الخطة، في استدعاء موديل (الـ planner) ممكن ياخد وقت. في الفترة
دي مفيش أي frame بيوصل للمستخدم، فبيحس إن حاجة هنجت. حاولت أضيف frame للتخطيط لكن اتكسر عقد موثّق في
الـ tests، ومحتاج تغيير في الـ client. فسبتها كحد معروف وكتبت الحل الصح (مؤشر في الـ client).

### 4.5 Context integrity

| Layer | Before | After |
|---|---|---|
| Count gap (PR #585) | prompt 4 / fold at 20 | prompt 8 / fold at 8; `from_env` clamps `summarise_after ≤ prompt_history` |
| Empty summariser output | summary became `""`, messages lost | treated as failure → marked fallback excerpt |
| Provider failure after good summary | good summary cut out | excerpt keeps oldest third **and** newest part |
| Token gap (C3) | "N messages not shown", content gone | after the turn, `compact()` folds what the prompt left out |
| Numbers / first message | whatever the summariser kept | **anchors**: deterministic, never summarised |

**Anchors** (`memory/anchors.py`): stored in `SessionState.anchors`, versioned with the summary (same write,
same `folded` count, same taint flag), so a stale concurrent fold cannot overwrite newer anchors.

* The session's **first user message** is pinned and is never evicted.
* Up to 14 anchors: short windows (±36 characters) around figures, links, and `【source=…】` markers.
* A figure with a unit/currency or a source outlives a bare number, so chatter cannot push out a price.
* Rendered **before** the prose, strongest first, because a prompt cut to a tight cap loses the end first.
* Old stored states without anchors still load (`test_state_written_before_anchors_existed_still_loads`).

### بالعربي — إيه الفكرة؟

الـ summary اللي بيكتبه موديل مش مضمون. فعملنا «مراسي» (anchors) بنبنيها بكود عادي من الرسايل نفسها: أول
رسالة للمستخدم + آخر جمل فيها أرقام أو روابط أو مصادر. مفيش موديل بيلمسها، فمفيش حاجة تضيع لو الموديل فشل أو
رجّع فاضي. وبنحطها قبل الـ summary لأن لو الـ prompt اتقص، الأرقام تفضل.

### 4.6 Observability

| Signal | Where |
|---|---|
| `agent_web_assist_total{agent}` | routing added a research helper |
| `planner_web_fallback_total{reason}` | planner left a web request toolless (`no_tool_plan` / `planner_error`) |
| `session_summaries_total{outcome}`, `session_summary_ms` | summariser `ok` / `failed` / `empty`, latency |
| `context_omitted_messages_total` + log `history left out of the prompt` | prompt could not show history |
| existing `tool_calls_total{tool,outcome}`, `tool_duration_seconds{tool}` | `web_search` attempts, outcomes, latency |
| existing `agent_routes_total{agent,method,team}` | who led, how it was decided |
| existing `turn` telemetry `timings` | planning, retrieval, generation, total |

No message text is logged by the new lines (counts and reasons only).

### 4.7 Autonomous research: the pre-answer evidence assessment

**The requirement (owner, 2026-12-20):** AURA decides for itself whether it can answer reliably, researches
when it cannot, does not wait for the word "search", says so plainly when research fails, and does not search
what it already knows. **What #591 had before this section:** research only for keyword requests
(`has_strong_web_intent`) — a no-keyword question such as "who is the CEO of Twitter" never reached the planner
(`needs_plan` False) and was answered from model memory. Probed with the real code, not assumed.

**Why it must be a step before the answer.** A model's own tool calls execute nothing (ADR-006), so a model cannot
notice mid-answer that it should look something up. The decision has to be made first.

```
message ──► skips (no model call)          ──► keyword request?  ──► research (no assessment call)
            resumed · helper sub-turn · agent-loop persona · already researching
            · self-contained (greeting, sum, translate, "write…") · fast mode without a freshness cue
                                              │ no
                                              ▼
                 EvidenceAssessor — ONE structured call, 8 s limit, never raises
                 reads: last messages · summary + anchors · memory · retrieved docs · session idle time
                                              │
                    freshness? · evidence sufficient? · conversation sufficient?   (three booleans)
                                              │
        needs_research = not conversation_sufficient and (freshness or not evidence_sufficient or verification)
                                              │
              ┌───────────────────────────────┴───────────────────────────────┐
     lead has web_search                                       lead has no web tool
     → request.research_query                                  → research helper (read-only, one hop,
     → plan runs; engine adds the search                         never wider than the parent's grant)
       if the planner scheduled none
```

**The three dimensions are separate booleans and the decision is computed in code** (`derive_decision`), so a
confident-sounding model cannot talk its way out of research:

| Dimension | Meaning | Deterministic guard on top of the model's answer |
|---|---|---|
| freshness | could it have changed since training? | — |
| evidence sufficiency | does the evidence *shown* support an answer? Memory of training data is not evidence | a fresh fact with **no** evidence at all cannot be "sufficient" (`no_evidence`) |
| conversation sufficiency | already stated in the chat, summary/anchors, memory, retrieval? | idle longer than `AURA_REASONING_EVIDENCE_CONVERSATION_MAX_AGE_S` (2 h) → not trusted for a fresh fact (`conversation_stale`) |

Structured output uses the repository's convention (`EVIDENCE_SCHEMA` in the `domain/output_schema.py` subset,
checked by `parse_structured`, a JSON-mode hint only when some provider supports it — the same rule as `/chat`
`response_schema`). Fields: three booleans, `kind` (`freshness` / `insufficient_evidence` / `verification` /
`none`), `reason`, `query`. Malformed output, a timeout or an error fall back to *no research requested*, i.e. the
behaviour before this section, and are counted.

**Research path without direct web tools.** If the lead persona has no `web_search`, the assessment still counts:
the kernel runs the research agent as a helper through the same `_run_helper` boundary as a routed helper
(read-only tools, no further delegation, same user / budget / taint, 60 s deadline) and hands its answer to the lead
as fenced evidence. No persona grant changes. If neither a direct tool nor a helper is possible, nothing is searched
and the grounding note says no web tool was available.

**`plan_mode=fast` — exact behaviour** (tested in `TestFastModeKeepsVerificationForTimeSensitiveQuestions`):

| Message in fast mode | Assessment call | Planner call | Search |
|---|---|---|---|
| strong request ("كم سعر الدولار اليوم", "search…", a link) | none | **none** | **yes** (was: never) |
| has a freshness cue ("who is the current CEO…", "هل فاز…") | one | **none** | yes if the assessment says so |
| anything else ("tell me a story") | none | none | no |
| `plan: false` (legacy flag) | same as fast | | |

Fast mode removes the *planner* from a research turn: the plan is the search and the answer, built in
`PlanningEngine.plan(skip_model=True)`. `auto`/`plan` modes run the planner as usual; `review` still holds the plan
for approval.

**Bounded execution**

* One assessment per turn: it is called from exactly one place in `run` and one in `stream`; a turn takes one of
  them. A helper sub-turn (`delegation_depth > 0`), a resumed approval and an agent-loop persona never assess.
  Research never triggers another assessment. Tested: `test_run_and_stream_each_assess_exactly_once`,
  `test_a_failing_search_is_bounded_and_reported_and_not_reassessed`.
* One research pass: the engine adds a search only when the plan holds **no** web step
  (`web_search` / `fetch_url` / `research_topic`); a planner's own search is never doubled.
* Timeout: `asyncio.wait_for(..., timeout + 1 s)` plus the router's own `timeout_s`; `CancelledError` is re-raised,
  never swallowed (a cancelled turn leaves nothing running).
* Search retries are the existing bounded ones (`max_attempts` 2, transient failures only).

**The query leaves the building, so it is treated as untrusted** (`safe_query`). The model that proposes it has read
private memory and untrusted documents. A word survives only if the person said it, or if it appears nowhere in
the memory / documents / summary / replies the assessor read; links and e-mail addresses go unless the person typed
them; a tainted turn searches the message itself; the kernel also runs `redact_secrets`. A poisoned document
therefore cannot ask for a secret to be searched.

**Answers that must not pretend** (`_web_grounding_notes`, system channel, ADR-006):
no web evidence reached the turn · a helper brought nothing · the search returned nothing · **results exist but none
addresses the question** (`results_support_query`, lexical and lenient — it catches "about something else", it does not
fact-check). A failed step already has its own note, which now also names its error kind; the grounding note is not
repeated for it. These notes are packed at priority 60 (was 25 like any scratchpad note) so a tight prompt cap
drops a knowledge chunk before it drops the honesty note.

**Measuring what it cannot guarantee.** `unverified_abstentions_total` counts final answers that say they lack
information when nothing was researched (`answer_abstains`). It never changes an answer or retries; it tells you how
often the assessor misses, so it can be tuned with data.

### بالعربي — الفكرة بالتبسيط

قبل كده AURA كان بيدور على النت لو الرسالة فيها كلمة زي «سعر» أو «ابحث». لو سألته «مين رئيس وزراء اليابان؟»
كان بيجاوب من ذاكرة الموديل، ممكن تكون قديمة. الموديل نفسه مايقدرش يقرر وهو بيجاوب إنه محتاج يدوّر (ADR-006)،
فالقرار لازم يتاخد **قبل** الإجابة.

بقى فيه خطوة صغيرة قبل كل إجابة، سؤال واحد للموديل بالـ JSON: (1) هل المعلومة ممكن تكون اتغيرت؟ (2) هل عندنا
دليل فعلاً — مش «أنا متأكد» — يدعم الإجابة؟ (3) هل المطلوب موجود أصلاً في المحادثة أو الذاكرة؟ والقرار النهائي
**بيتحسب بكود** مش بيتاخد من كلام الموديل: لو المعلومة ممكن تتغير ومفيش أي دليل قدامنا، بندوّر حتى لو الموديل
قال «أنا عارف». ولو المحادثة كانت ساكنة أكتر من ساعتين، الأرقام القديمة اللي فيها ماتتحسبش دليل.

اللي مش محتاج بحث (تحية، عملية حسابية، ترجمة، «اكتب لي…») بيتخطى الخطوة من غير ولا استدعاء موديل. وفي
الـ fast mode: المطلوب الواضح (سعر، خبر، رابط) بيدوّر من غير ما يستدعي الـ planner خالص، والكلام العادي يفضل
سريع. ولو الشخصية مفيهاش بحث (زي Finance) بنشغّل الـ Research Agent كمساعد بنفس حدود الصلاحيات، من غير ما نوسّع
صلاحيات أي شخصية.

والأمان: جملة البحث بتخرج على النت، فبنعتبرها بيانات مش موثوقة: كلمة جاية من الذاكرة الخاصة أو من مستند
مشبوه بتتشال، ومحدش يقدر يخلّي النظام يبحث عن سر.

### 4.8 Who searches the web, and what happens when a tool finds nothing

**The rule (owner, 2026-12-21).** Only the **Research Agent** searches the open web. Every other agent works
offline; when one needs something from outside, the question goes to the Research Agent, which searches. Two
named exceptions: the **Orchestrator** (unrestricted by design, `allowed_tools=None`) and the **Engineer** (its
agent loop cannot delegate, so without the tools it would lose documentation and error-message lookups entirely).

Checked, not assumed: with `web_search` registered, only those three personas are offered a web tool; Finance,
Health, Task Planner, Coding, Decision and Analyst hold none. `TestTheWebBelongsToTheResearchAgent` pins both
halves (no other persona is granted one; the three holders are exactly the named ones), so a future grant fails a
test rather than slipping in. This is also why the Finance Advisor grant (§10) stays out: the rule gives it the
Research Agent as its way out, and the two existing security tests stay as they are.

**Two ways a question reaches research**

| Trigger | When it runs | Mechanism |
|---|---|---|
| The evidence is missing or stale | before the answer (§4.7) | assessment → lead searches itself (Research Agent, Orchestrator) or a research **helper** runs first (everyone else) |
| **A tool found nothing** | after the plan ran, before the answer | `_handoff_after_tools` → the research helper, once |

**A tool found nothing** (`kernel/research_handoff.py`, deterministic): a read-only, non-web tool step that
succeeded with an empty result (empty list, `count: 0`, "not found", "لا توجد نتائج") or failed with `not_found`.
Writes never count; a web step never counts (research does not recurse); a broken tool (timeout, error) is not
"nothing there". When it happens the kernel hands the question to the Research Agent as a helper, and the answer
comes back as fenced evidence that taints the turn, exactly like a routed helper.

**Guards**

* **One research pass per turn, shared with the pre-answer assessment.** Nothing runs if research already ran,
  was scheduled (`research_query`, a web-assist helper, a web step in the plan), or the turn is itself a helper's.
* **Only a public question.** The assessment gained a fourth field, `public` — true for a world fact, false for
  the person's own data, documents, accounts or plans. A private question is never searched, *before or after*
  the answer, however much evidence is missing. This closed a gap in §4.7: an unanswerable question about the
  person's own documents used to qualify as "insufficient evidence" and would have been sent to the public web.
  A model that omits the field is treated as public (back-compatible); a model that says `false` keeps it off.
* The helper task is built from the person's own words, never from the tool's arguments.
* The Research Agent as the *lead* is not switched off by `plan_mode=fast`: without a freshness cue it is still
  assessed (its reason to exist), still skipping greetings, sums and translation.
* The Engineer (agent loop) is never handed a post-tool helper: it plans every turn with its own tools.

### بالعربي — القاعدة والـ handoff

القاعدة: الـ **Research Agent** هو الوحيد اللي بيدوّر على النت. أي agent تاني بيشتغل offline، ولو محتاج حاجة من بره
بيروح للـ research agent وهو اللي يدوّر. فيه استثنائين اخترتهم: الـ Orchestrator (مفتوح الصلاحيات من الأساس) والـ
Engineer (الـ agent loop بتاعه ماينفعش يفوّض). اتأكدت من الكود إن مفيش persona تانية معاها ويب، وكتبت test بيثبّت ده.

والحالة اللي كانت ناقصة: أداة اتنفذت ورجّعت فاضي («مش لاقي»، `count: 0`). دلوقتي السؤال بيروح للـ research agent
مرة واحدة بس في الدور، ومش لو الأداة بتكتب حاجة، ومش لو السؤال عن بياناتك الخاصة (الـ assessor دلوقتي بيحدد هل
السؤال «عام» ولا «خاص»، والخاص مابيتبعتش للنت أبداً).

## 5. Files changed

`aura_core/planning/evidence.py` (new: the assessment) · `aura_core/kernel/research_handoff.py` (new: a tool found nothing) · `aura_core/domain/planning.py` (`Goal.research`) ·
`aura_core/kernel/claims.py` (`answer_abstains`) · `aura_core/prompts/library.py` (`task.evidence_assessment`) ·
`aura_core/domain/web_intent.py` (moved from `tools/`, now also `has_strong_web_intent`,
`with_earlier_question`) · `aura_core/tools/web_intent.py` (re-export) · `aura_core/agents/routing.py` ·
`aura_core/planning/engine.py` · `aura_core/kernel/kernel.py` · `aura_core/memory/anchors.py` (new) ·
`aura_core/memory/session.py` · `aura_core/context/engine.py` · `aura_core/config/settings.py` (PR #585) ·
`aura_core/observability/metrics.py` · `aura_core/container.py`.

Why `domain/`: an architecture test (`test_engine_boundaries.py`) rejected `agents → tools`, which would have
joined the dependency knot. The pure functions moved to the layer everyone may import.

## 6. Tests

New: `test_web_assist_routing.py`, `test_web_grounding_notes.py`, `test_web_search_reliability.py`,
`test_session_memory_integrity.py`, `test_gold_conversation_scenario.py`; extended
`test_web_search_fallback.py`, `test_context_window_improve.py`.

| Required case | Test |
|---|---|
| Gold price without saying "search" | `test_web_assist_routing`, scenario turn 0 |
| USD/EGP rate | scenario turn 4, `test_a_misbehaving_planner_still_searches_exactly_once` |
| "Search for its price in EGP" | `test_web_search_fallback::TestTheReferentReachesThePlanner`, scenario turn 2 |
| Several entities in the chat | scenario (gold, dollar, ounce in one session) |
| AI news | `test_an_explicit_or_daily_changing_request_does_search` |
| General knowledge / maths: no search | `test_a_general_question_does_not_search`, `…only_looks_web_shaped…` |
| Planner RESPOND / empty plan / timeout | parametrised in `test_web_search_reliability` |
| SearXNG timeout / unreachable / 503 / not-SearXNG | `TestSearchFailures` (bounded: ≤ `max_attempts` requests) |
| Empty results | `test_an_empty_search_is_reported_as_empty_not_as_failure` |
| Duplicate execution | `test_the_planners_own_search_is_not_doubled`, `…exactly_once` |
| First message after 10 / 25 exchanges | `TestTheFirstMessageSurvives` |
| Old numeric value exact | `test_an_old_numeric_value_is_still_exact` |
| Several summary updates | `test_after_twenty_five_exchanges_and_many_folds` |
| Summariser failure / empty | `TestSummaryFailureRecovery` |
| Concurrent messages | `TestConcurrency` |
| Token-budget truncation | `TestTheTokenBudget` |
| Environment overrides | `TestEnvironmentOverrides`, `test_env_cannot_reopen_the_gap` |
| End-to-end gold chat | `test_gold_conversation_scenario.py` |

Evidence assessment (`test_evidence_assessment.py`):

| Required case | Test |
|---|---|
| Persona without direct web tools, research helper available | `TestAPersonaWithoutWebToolsCanStillResearch` (helper searches once; lead does not; never wider than the parent's grant; no helper and no tool → no search) |
| Time-sensitive question under `plan_mode=fast` | `TestFastModeKeepsVerificationForTimeSensitiveQuestions` (assessed, researched, **zero planner calls**) |
| Ordinary conversation under fast mode keeps the fast path | `test_ordinary_conversation_stays_on_the_fast_path`, `test_the_legacy_plan_false_flag_is_the_fast_path_too` |
| Model confident, evidence stale or insufficient | `test_a_confident_model_with_no_evidence_is_overridden`, `test_the_same_follow_up_after_a_long_idle_gap_searches`, `TestTheDecisionIsComputedNotTrusted` |
| Follow-up answerable from the anchors | `test_a_follow_up_answerable_from_the_anchors_does_not_search` (and the assessor was shown the anchors) |
| Follow-up that needs new external information | `test_a_follow_up_that_needs_new_external_information_searches` |
| Results exist but do not support the claim | `test_results_that_do_not_address_the_question_are_called_out`, `TestResultsMustAddressTheQuery` |
| Cancellation and timeout | `test_a_slow_router_is_cut_off_at_the_timeout`, `test_cancellation_is_not_swallowed`, `test_a_cancelled_turn_leaves_nothing_running`, `test_a_slow_assessor_is_bounded_by_its_own_timeout` |
| Not assessed twice across stream / non-stream | `TestAssessedOncePerTurnOnEveryPath` (one call per turn on each path; the helper sub-turn adds none) |
| No duplicate search | `test_the_planner_already_scheduled_a_search_so_none_is_added` |
| Assessment failure keeps existing behaviour | `TestAssessmentFailureChangesNothing` (raise, timeout, invalid) |
| Research failure is communicated, bounded, not re-assessed | `test_a_failing_search_is_bounded_and_reported_and_not_reassessed`, `test_an_empty_search_says_no_source_was_found` |
| A planted word cannot be searched | `TestTheQueryLeavesTheBuilding` |
| Counted with its cause | `TestMetrics`, `TestSkipsAreCountedAndExact` |

**What the scenario test does not prove:** no real model runs. It proves routing, planning, the search call,
memory, and what the final prompt contains. How a real model words an answer is untested.

Existing tests changed (intent unchanged, coupling to a format removed):
* `test_history_summary_taint.py`: asserted the summary text starts right after the heading; anchors now lead.
* `test_context_budget.py`: pins the new defaults (8 / 8 / 4).
* `test_context_window_improve.py::TestNoHistoryHole`: rewritten for the new invariant.

### Results (executed, 2026-12-20/21)

The sandbox's Python drifts from `requirements.lock`, so local results do not stand for the locked environment;
**CI is the authority**, and it found two things local runs had missed (below).

| Run | Result |
|---|---|
| The 15 test files this work adds or touches (evidence assessment, routing, grounding, search reliability, memory integrity, gold scenario, fallback, strong words, context window/budget, summary taint, web intent, task spec, plan modes, agent routing) | **457 passed, 0 failed** (107 of them in `test_evidence_assessment.py`) |
| `tests/architecture`, new code vs clean `origin/main` (same sandbox) | 528 passed, 2 failed — **the same 2** (`test_api_reachability`) fail on clean main |
| `tests/` outside `unit`, `architecture`, `load`, `benchmarks` | 5 failing on **both**, identical sets |
| Whole `tests/unit`, new code vs clean `origin/main`, earlier state of this branch | 223 failing/erroring on **both**, identical sets (environmental). **Not repeated** for the final head: main moved (media, ADR-084) and a full local run takes ~50 min; CI's three shards run it instead |
| CI, first run with the evidence assessment | **1 failure**: `test_task_spec_roundtrip` (a new `TurnRequest` field must be classified). Fixed (`REBUILT_FIELDS`); a review session had made the same fix in parallel and the two were merged |
| `tests/architecture` after adding `planning/evidence.py` | caught the new model call: it must be listed in `ROUTER_CALLERS` with a reason. Done |
| Not run | `tests/load` (needs real Postgres/Qdrant/Redis), the legacy `unittest` tree (CI gates it), the Flutter client, a type checker (none is configured for the backend), any real model or real SearXNG |

Lessons recorded: CI runs `pytest tests`, not `tests/unit` (an earlier `plan` frame passed unit tests and broke
`tests/e2e`); and every new `TurnRequest` field, model caller and Goal field meets a fitness test that only a full run
finds.

## 7. Known limitations and remaining risks

1. **A 400-token prompt cap cannot hold persona prompt + fences + memory + this much history.** At the cap
   the contract is "cap respected, omission visible, first message and the strongest figures first" — not
   "everything". P3 decides how much this matters.
2. **A fold per turn under a tight cap.** `compact()` runs after every turn that left history out: one
   summariser call per turn, off the answer path.
3. **Snippets, not pages.** The forced search uses `web_search` only: titles and snippets. A price that is not in
   a snippet needs `fetch_url`, which the planner (not the fallback) must choose.
4. **The search query** is the message plus the earlier question, not an LLM-resolved rewrite. Good enough for
   "its price in EGP"; unproven for harder references.
5. **Keyword intent** remains keyword intent. A request with no price/search/news word that still needs
   current facts ("who is the minister now") is left to the planner.
6. **Helpers are sequential and stateless.** The web helper sees only its task text. Parallel helpers would cut
   latency but change a documented design (ADR-079); not done.
7. **Stickiness is unchanged for non-web messages.** The client still sends `previous_agent` and a short
   follow-up still keeps the previous persona; only web requests get a helper.
8. **The client was not changed.** The `web_assist` flag in `route` relies on the client ignoring unknown route
   keys, and the web helper's step on it rendering like any other helper step (not run on a device).
9. **No indicator while the planner runs** (see §4.4).
10. **The assessment is only as good as the model that makes it.** The rule on top is deterministic, the three
    answers are not. A weak model can miss freshness (a missed search) or over-claim it (an unnecessary one). The
    skip rules keep the cost to one small call on ambiguous questions; `evidence_assessments_total` and
    `unverified_abstentions_total` are how you find out.
11. **Evidence age is only known for an idle session.** Within one continuous conversation a price quoted three
    hours ago still counts as "in the conversation" — messages carry no timestamps. The idle-gap rule covers the
    returning user, not the long session. Stamping anchors is the fix, not done.
12. **The helper path adds a model turn** (≤ 60 s) and runs *before* the lead; with a slow provider that is the
    most likely remaining source of a long wait. Not parallelised (ADR-079).
13. **Honesty notes under a very small cap.** They now outrank knowledge and history in packing (priority 60), but
    at the 400-token default the persona prompt and fences can leave no room for any note. Verified with a
    4000-token cap in tests, observed truncated at 400 in a probe. P3 (the real cap) decides how much this matters.
14. **`results_support_query` is lexical.** It catches results about something else; a result about the right
    thing with the wrong number passes.
15. **Agent-loop personas (the Engineer) are not assessed:** they plan every turn with tools anyway.

## 8. How to run the tests

```bash
cd aura_backend
python -m pytest tests/unit/test_web_assist_routing.py tests/unit/test_web_grounding_notes.py \
  tests/unit/test_web_search_reliability.py tests/unit/test_session_memory_integrity.py \
  tests/unit/test_gold_conversation_scenario.py tests/unit/test_web_search_fallback.py \
  tests/unit/test_context_window_improve.py tests/unit/test_context_budget.py -q
python -m pytest tests/architecture/test_engine_boundaries.py -q
```

## 9. Production verification checklist (after deploy — nothing here has been done)

1. **Railway:** read the *value* of `AURA_LLM_MAX_PROMPT_TOKENS`, `AURA_LLM_TIMEOUT_S`, `AURA_WEB_SEARCH_URL`,
   `AURA_WEB_SEARCH_TIMEOUT_S`. Confirm no `AURA_MEMORY_*` override reintroduces the gap (the clamp will
   correct it, but note it).
2. **SearXNG:** `curl "$AURA_WEB_SEARCH_URL/search?q=gold+price&format=json"` from inside the network → HTTP 200,
   non-empty `results`, `unresponsive_engines` mostly empty.
3. **Replay the chat** in a fresh session (the 11 messages in §1). Expect: turns 2, 3, 5, 6 search; turn 11
   uses the ounce price and the dollar rate from earlier and labels the result as a calculation.
4. **For each turn, read `route`** in the `done` frame: `lead`, `agents`, and `web_assist: true` where Finance
   led. This settles P1.
5. **Metrics** (`/metrics`): `agent_web_assist_total`, `planner_web_fallback_total` should be non-zero on step 3;
   `session_summaries_total{outcome="failed"|"empty"}` should stay near zero; `tool_calls_total{tool="web_search"}`
   attempts per turn ≤ 2; `context_omitted_messages_total` flat on short chats.
6. **Latency:** p95 of `tool_duration_seconds{tool="web_search"}` and of turns with `web_assist` (this settles P2).
7. **Evidence assessment** (set `AURA_REASONING_EVIDENCE_ASSESSMENT=true`, the default, on a model provider):
   ask "who is the current CEO of Twitter" in a fresh chat with no search word → expect a `web_search` step and
   `evidence_assessments_total{decision="research",source="model"}`; ask "what is the capital of France" →
   `decision="none"`, no search; ask "hi" → `source="skipped",detail="self_contained"`.
8. **Fast mode:** repeat with `plan_mode=fast`: the CEO question still searches (check `plans_created_total` does not
   move for it), "tell me a story" does not and shows `detail="fast_mode"`.
9. **Helper path:** pin the Finance Advisor, ask the CEO question → a `route`-less helper step ("Research Agent")
   and one `web_search`.
10. **Hand-off after a tool:** ask something public whose planned tool returns nothing (a knowledge search for a topic
    the knowledge base lacks) → expect a helper step and `tool_research_handoffs_total{status="started"}`;
    ask about the person's own documents (nothing found) → no web request and `detail="private"` on the assessment.
    **Rates:** `evidence_assessments_total{source="fallback"}` should stay small (`detail` = timeout / invalid /
    error); a high rate means the assessor's model or timeout (`AURA_REASONING_EVIDENCE_ASSESSMENT_TIMEOUT_S`) needs
    attention. `unverified_abstentions_total` should fall after deploy.
11. **Failure drill (staging only):** stop SearXNG, ask for the dollar rate → the answer must say it could not
   retrieve it, and must not give a number.

## 10. Decisions that are yours

* **Give `finance_advisor` `web_search` directly — tried, reverted, needs your explicit decision.** It works
  (one fewer model turn), but CI showed it contradicts two security tests that state a deliberate boundary:
  `test_tools_review_engine.py::test_confirmation_gated_and_network_tools_are_not_granted_to_personal_data_personas`
  (no `untrusted_content` tool for `task_planner`, `finance_advisor`, `health_companion`, `coding_agent`) and
  `test_web_search_tool.py::test_engineer_and_research_agent_hold_search_and_fetch` (`web_search` only for the
  Engineer and the Research Agent). The reason is sound: a persona that holds financial records and can also write
  them (`create_finance_record`, `propose_expense`) should not also read hostile web text. Taint makes a write after a
  web read ask for confirmation, but the boundary is stricter than that. Passing CI needed those tests *relaxed*,
  which is a security-policy change, so it was not done. **Today's answer is the research helper**, which is
  stateless, read-only, sees only the search task (not the persona's data), and returns fenced evidence. To grant
  directly instead: add the two tools in `registry.py` and change those two tests, as one deliberate decision.
* **Raise `AURA_LLM_MAX_PROMPT_TOKENS`** for hosted providers if P3 shows it is near 400.
* **Parallel helpers** (ADR-079 change) if sequential helpers prove to be the hang.
