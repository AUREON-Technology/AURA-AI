# Plan: chat backups and an honest limit message

**Status:** built 2026-12-24, tests in the pull request. Not deployed. Off until `AURA_CHAT_BACKUPS` and
the providers' `AURA_PROVIDER_<NAME>_DAILY_USD` are set. ADRs: [030](../architecture/030-hosted-open-weight-inference.md)
amendment 3, [033](../architecture/033-claude-for-complex-requests.md) amendment 2026-12-24.

## What went wrong (2026-12-24)

Every live chat ended with "Cloud AI is currently unavailable". The only provider allowed to chat
(`hosted1`) was refusing calls. The reason it gave was not logged, so this is inferred: about 108 calls in
24 hours, most of them live speed tests, against a published limit of 100 a day. `hosted2` and `claude1`
were healthy and fenced to the Engineer. Helper steps (which agent, which skill, is research needed) spent
several of those calls per message, and one of them had failed on every call that week because its schema
did not meet the provider's strict rules.

## User decisions (do not re-ask)

- **2026-12-24:** OpenRouter (`hosted2`) is the first chat backup and Claude (`claude1`) the second.
  This amends the 2026-11-17 and 2026-12-03 decisions that kept both to the Engineer.
- **2026-12-24:** the cost is divided between the two.
- **2026-12-24:** "OpenRouter 2 dollars, and Claude 3 dollars per day at all (in all usage)." Each provider
  has its own daily cap over everything AURA uses it for, coding included, and chats divide 2 to 3 to match.
- **2026-12-24:** a small model on the Hostinger server is the last backup, in place of the four old AURA
  services there.
- **2026-12-24:** build all three, as a draft pull request.

**Still the owner's:** whether `hosted1` moves to a paid plan, merging, and every
live setting.

## How it works

1. The main provider answers while it can.
2. When it is at a limit, down or refuses the request, the paid backups follow. `hosted2` goes first, and
   `claude1` takes a chat once `hosted2` has used more of its own cap, so with caps of $2 and $3 the money
   divides 2 to 3. Coding work counts too: after a day of heavy coding on Claude, chats stay on `hosted2`.
   If one is down or at its cap the other takes every chat, up to its own cap.
3. AURA's own small model is last: typed chats only, one at a time, no tools.
4. When nothing can answer, the error carries the time the first of them is free again.

Rules: only the answer uses a backup, never a helper step; a paid backup never receives private content;
a paid backup needs a daily cap.

**The daily caps** (`llm/spend.py`). `AURA_PROVIDER_<NAME>_DAILY_USD` stops a provider at that amount per UTC
day over all its work, in every process on the same Redis (gateway workers and `aura-worker`). Nothing did
this before: `AURA_DAILY_COST_CAP_USD` is declared in the settings and read nowhere.

- The most a request can cost is counted before it is sent, and replaced by the real cost afterwards. So a
  large coding step can be refused while a little of the cap is left.
- The real cost is the charge the provider reports, or for Claude its tokens with cached input at the cache
  prices. Otherwise it is tokens times `COST_INPUT`/`COST_OUTPUT`.
- A cap with no price, or one plainly in the wrong unit, refuses: the provider is not used and
  `GET /admin/status` → `daily_spend` says why.
- With Redis down, each process keeps to its own part of the cap.

**A coding task at the cap.** The next step goes to another provider only if its slot may receive private
code (`MAX_DATA_CLASSIFICATION=sensitive`) and is not fenced to other work, as when the first one is down.
Otherwise the task ends with `limit_reached` and the time, midnight UTC. What earlier steps did stays done.

**The main provider's requests.** Replies say how many are left. Below 10% (at least 3) they are kept for
answers and helpers fall back to word matching. A cooldown learned by one process reaches the others within
a second. A `429` is now logged with the limit it names.

## The app

- **Limit card:** "AURA is at its limit for now", the time, and a button that wakes at that time. The stored
  row keeps the `Connection Error` prefix, so an older app still shows its Retry card.
- **Backup notes:** "About this answer" names the backup. When documents or memories were left out, a line
  under the answer says so. While the small model prepares its answer, the wait says why.
- **Retry** swaps the failed turn for the new one in a single step.
- **Privacy text** names Groq, OpenRouter and Claude. Arabic and English.

## Turning it on

Settings: [`control-plane.md`](../deployment/control-plane.md), "Chat backups". Order: deploy the code,
check both providers' COST values, set the list without `vps` and both daily caps, then send a chat with the
main provider at its limit and look at `chat_backups` and `daily_spend` in `GET /admin/status`. Release the app for the card.

The server model: [`deploy/chat-backup-model/docker-compose.yml`](../../deploy/chat-backup-model/docker-compose.yml).
It publishes no port. A Cloudflare Tunnel is the only way in, and the model refuses calls without its key.
The owner makes the tunnel (public hostname to `http://model:8080`) and enters both secrets. Both images are
pinned by digest; the model's is the one tested.

Add `vps` to `AURA_LLM_PROVIDERS` and `AURA_CHAT_BACKUPS` **together, and only once this code is live**. An
older release ignores the backup list, so there `vps` would be an ordinary provider for every kind of work,
private content included. Set its API key first: a listed provider whose key is missing stops the boot.

**Tested on that server, 2026-12-24** (0.7 CPU, 2 GB, five single runs, short prompts):

| Prompt | Result |
| --- | --- |
| English, 133 tokens out | 18.9 s, 7.4 tokens/s, a good answer |
| Egyptian Arabic thank-you note, 160 tokens out | 21.7 s, 7.9 tokens/s, not usable: one sentence repeated until the limit |
| The same note with the repeat penalty | 21.6 s, no repeating: two usable options and one that made little sense, cut off by the limit |
| Plan a week in five points, in Egyptian Arabic, with the penalty | 17.7 s, answered in formal Arabic and planned five weeks |
| Arabic gold price, told it cannot look things up | 16.4 s, correctly said it had no live price |

Prompts are read at about 16 to 20 tokens/s, so a full 700 in and 300 out should take about 75 to 85 s
(calculated, not run). The process used about 0.75 GB; the container's peak, file cache included, touched the
2 GB cap with no out-of-memory stop. The server file keeps the repeat penalty.
Its Arabic is weak rather than unusable, one more reason it is last.

## Not proven

Nothing here has run live. The caps have been tested with stand-in providers, not against a real bill, so
compare `daily_spend` with each provider's own usage page after the first day. `hosted2` has never answered a real AURA turn. The small model has answered
only from inside its own container: not through the tunnel, not through AURA, and not with the other
product under load. Its Arabic is weak.

## Out of scope

The memory restarts of the gateway (`AURA_WORKERS=2` suggested), and raising the main provider's limit.
