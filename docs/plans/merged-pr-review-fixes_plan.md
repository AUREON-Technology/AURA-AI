# Plan: fixes from the review of the PRs merged on 2026-12-20/21

Review of #582-#599 on 2026-12-21 (main at `7449b40`). The owner chose "Fix all" on 2026-12-21.
Branch `claude/merged-pr-review-fixes`. No screen changes, no migration, no Railway change.

## User decisions (do not re-ask)

- 2026-12-21: fix every finding of the review in one draft PR (owner: "Fix all").

## Decisions made in building (from the review's proposed fixes)

1. **Picture prompt privacy (#589/#590, ADR-084 d7):** a SENSITIVE turn holds the image prompt for
   confirmation for every reason except an allow-list of non-private ones (`public_web_output`).
   Attached chat files (recorded as `caller_evidence`), earlier private turns (`session_history`),
   sent pictures, delegated parents and workspaces now hold; so does a SENSITIVE scope with no reason.
2. **Console limits of 0 (#588):** 0 always means "no limit" for limits a SuperAdmin set in the
   console. The old "month 0 and day 0 = no messages" reading stays for `AURA_PLAN_CATALOGUE` only.
3. **Refusal window:** windows are checked month, day, hour, so a refusal names the window that
   refills last.
4. **Background helpers:** a helper agent counts against the month only, not the hour or the day.
5. **Requeue race (#595):** a second approve or retry for a task this process already queues is
   409; a losing request never removes the winner's queue entry; the spec (with its approvals) is
   written only by the request that won the compare-and-set.
6. **Picture descriptions (#589):** a kept description counts like an attached file: the plan's
   per-chat count (3 on Free) and the storage meter; none is kept when the chat's files are off.
7. **Source notes (#593):** a copied source label that matches no source is dropped only when it is
   AURA's own id (`【...】`, `chat-file-…`, `…@v…`, `chunk-N`, uuid/hash, `name-<hex>`); a note such
   as `(source: WHO)` stays. Same rule in the app.
8. **Expired made files (#590):** past `expires_at` a file reads as gone (get, read, preview, list,
   usage, quota) before the purge; the daily purge runs batches until one comes back short (max 50).
9. **Code-made files (#590):** an MP4 made by `make_files_with_code` counts against `videos`;
   code-drawn pictures stay `files` (the `images` allowance is for AI pictures). The sandbox gate is
   its own plan flag `code_files` (Free false, Pro/Team true; a catalogue that omits it falls back to
   `videos_per_month > 0`); the cloud gate gets the person's real Engineer entitlement.
10. **Rotated Cloudflare token (#592):** the replaced client closes after the request timeout, not
    at once, so a request in flight finishes.
11. **Forced web search (#585/#591):** bare "news"/"headlines" and bare Arabic "سعر/اسعار/اخبار" no
    longer force a search (named prices, "latest/today's news", "اخبار النهارده" still do); a short
    forced query takes the earlier question only when the message points back at it ("its price",
    "سعره", "ده").
12. **0059 / concurrent indexes:** an INVALID index left by an interrupted concurrent build is
    dropped concurrently and rebuilt on the retry.
13. **#587:** a worker fills a lexical shard in batches of 500 chunks.
14. **Usage counters (#588):** a daily job deletes hour counters older than 48 h and day counters
    older than 40 days (`purge-usage-windows`, 04:20 UTC).

## Not done here (needs the owner)

- **Token caps reserved per turn (#588):** concurrent turns can still overshoot an hour or day token
  cap, because tokens are checked before a turn and counted after it. Reserving needs a per-turn hold
  size and a settle step at the end of every turn path (chat, stream, tasks, voice): a design choice.
- **Cloudflare token scope:** use a Workers AI-only token in the console, not the account token.
- **`AURA_PROVIDER_HOSTED1_MAX_DATA_CLASSIFICATION=sensitive`** would let attached chat files reach
  the hosted provider; decide before setting it.

## Verification

`pytest` over `tests/` (no torch here), and the new tests named in the PR. The Flutter test for the
source-note rule runs in Client CI (no Flutter SDK here).
