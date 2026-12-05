# Phone Engineer tab, later phases. Implementation Plan

**Spec:** `docs/superpowers/specs/2026-12-05-aura-ide-phone-later-phases-design.md`. Client only,
from `aura_client/`. No test skipped or disabled; each task ends green with one commit.

- [ ] **L1 Output blocks.** `OutputBlock` model + `EngineerRun.blocks`; `OutputBlocksView`; Activity
  detail uses it. Tests: parse (unknown type skipped), each block, truncated note.
- [ ] **L2 Reconnect.** `reconnect(linkId)`; idle card with Reconnect on the Remote Control page.
- [ ] **L3 Remote sessions data.** `remote_sessions_repository.dart`: projects, sessions, events (long
  poll), commands (message, stop), file content; error mapping (`link_idle`, `desktop_offline`, 404).
- [ ] **L4 Joined session page.** Events list, follow loop, composer (Send, Stop), reconnect on
  `link_idle`, `ServerApprovalsBanner`, route `/engineer-remote-session/:id`.
- [ ] **L5 Projects.** List page, project page, menu entry, routes.
- [ ] **Finish.** Status doc, analyze, full test, merge main, push, message the parent.
