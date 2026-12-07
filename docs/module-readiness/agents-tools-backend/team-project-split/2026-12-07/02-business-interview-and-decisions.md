# Team project split: decision log

Source of every decision below: the owner (USER), in the interview on 2026-12-07. Option letters are the
ones offered in the conversation. Recommendations I made are marked as such.

| ID | Question | Decision | Option |
|---|---|---|---|
| D-1 | How is the work split? | The AI splits the project into **as many tasks as there are participants**. No roles or skills are modelled. | owner's own description |
| D-2 | Who gets which task? | Tasks go into a **shared pool**. Each participant **chooses one**; a chosen task **disappears from everyone else's list**. Two people choosing the same task at once: the first wins, the other is told it was taken. | owner's own description |
| D-3 | A member holds a task and does not finish. | The **member can return it** to the pool, and the **admin can unlock it** if the member is absent. A returned task shows to others again. | C (recommended) |
| D-4 | What does the AI do in a member's space? | The AI **decides the project type from the PDF** and uses the matching agent: code projects use the Engineer, non-code projects a general agent. | C (I recommended B first) |
| D-5 | What does the admin see? | **Status plus the final output the member chooses to hand in** (a "Deliver" button). The admin never sees the member's chat. | C (recommended) |
| D-6 | Who counts as "the team"? | When submitting the PDF the **admin ticks who takes part**; the split is made over the ticked people only. The admin may or may not tick themselves. | C (recommended) |
| D-7 | What happens to the work when a task is returned? | It **stays with the first member in their private chat**; the next person starts from scratch and sees nothing of it. | A (recommended) |
| D-8 | Can a member take more than one task? | **One at a time.** After delivering, they may choose another **if one is still free** (nobody holds it). | B (recommended) |
| D-9 | Does the admin review the split first? | **Yes.** The admin sees the proposed split, edits titles and summaries, then presses "Publish"; only then do members see it. | B (recommended). Note: the owner's first description had the split going straight to members; this was asked and changed. |
| D-10 | A member holding a task is removed from the workspace. | The task **returns to the pool automatically** and the **admin is notified**. | C (recommended) |
| D-11 | Language of task titles and summaries? | **The admin chooses the language** when submitting the PDF. | C (recommended) |
| D-12 | Who is notified, and when? | **Selected participants** when the split is published; the **admin** when someone delivers, and when a member is removed and their task returns (D-10). No notice for every claim or return (the status screen shows those). | B (recommended) |
| D-13 | What happens after everyone delivers? | **Version 1: the admin reads the outputs and assembles them.** AI assembly of the parts into one output is a later phase. | C (recommended) |
| D-14 | A second PDF, or a re-split? | **One active project per workspace.** After publishing, the admin may edit **tasks nobody holds**; a full re-split means cancelling the project and starting again. | C (recommended) |
| D-15 | Which plans get the feature? | **Paid plans only** (team workspaces). The free plan gets a clear "not available on your plan" answer. Detailed limits are added after real cost is measured. | B (recommended) |

Isolation (owner, stated twice): every member works in a space that is completely separate from every other member's.

## Assumptions (not asked; owner may correct)
- **PDF size and scans:** reuse the existing project-attachment limit (25 MB, ADR-064) and its reader (OCR where an engine is configured). No new limit.
- **Participants cap and a monthly split cap:** not set in version 1 (see D-15).
