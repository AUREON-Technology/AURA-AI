# Plan: chat backups and an honest limit message

**Status:** built 2026-12-24, tests in the pull request. Not deployed. Off until `AURA_CHAT_BACKUPS` and
`AURA_CHAT_BACKUP_DAILY_USD` are set. ADRs: [030](../architecture/030-hosted-open-weight-inference.md)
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
- **2026-12-24:** a small model on the Hostinger server is the last backup, in place of the four old AURA
  services there.
- **2026-12-24:** build all three, as a draft pull request.

**Still the owner's:** the daily dollar amount, whether `hosted1` moves to a paid plan, merging, and every
live setting.

## How it works

1. The main provider answers while it can.
2. When it is at a limit, down or refuses the request, the paid backups follow. `hosted2` goes first, and
   `claude1` takes a chat once `hosted2` is far enough ahead in dollars to pay for it, so each ends the day
   at about half. If one is down the other may use the whole amount.
3. AURA's own small model is last: typed chats only, one at a time, no tools.
4. When nothing can answer, the error carries the time the first of them is free again.

Rules: only the answer uses a backup, never a helper step; a paid backup never receives private content;
the paid ones stop together at one daily amount counted across all processes. A model that thinks beyond
its answer can pass the amount by about one answer.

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
check `hosted2`'s two COST values, set the list without `vps` and a daily amount, then send a chat with the
main provider at its limit and look at `chat_backups` in `GET /admin/status`. Release the app for the card.

The server model: [`deploy/chat-backup-model/docker-compose.yml`](../../deploy/chat-backup-model/docker-compose.yml).
It publishes no port. A Cloudflare Tunnel is the only way in, and the model refuses calls without its key.
The owner makes the tunnel (public hostname to `http://model:8080`) and enters both secrets. Pin the two
image digests before deploying. Add `vps` to the settings only after one English and one Arabic question
have been answered and timed, memory has stayed under 2 GB, and the other product there was not slowed.

## Not proven

Nothing here has run live. `hosted2` has never answered a real AURA turn. The small model's speed on that
server, and its Arabic, are not measured.

## Out of scope

The memory restarts of the gateway (`AURA_WORKERS=2` suggested), and raising the main provider's limit.
