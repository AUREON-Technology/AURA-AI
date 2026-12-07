# Team project split: summary

Status: PLAN. Fifteen owner decisions (D-1..D-15) and 23 requirements recorded. No code, no readiness verdict.

Flow: an admin on a paid team workspace submits a project PDF, picks who takes part and the language; the AI proposes one task per participant; the admin reviews, edits and publishes; participants get a notice and each chooses one task from a shared pool (it leaves the pool for the others); the chosen task opens in that member's own completely separate space and the AI starts, with the agent picked from the project type (Engineer for code, a general agent otherwise). A member can return a task, or deliver; after delivering they may take another free one. The admin sees status and delivered outputs, never the chat, and can unlock a task. A removed member's task returns to the pool. One active project per workspace. AI assembly of outputs is a later phase.

Key findings: a new team-scoped entity in Postgres (migration with downgrade) is needed, because ADR-034 keeps chats and agent runs per person; claiming must be atomic; code projects depend on the Engineer, which is off by default.

Next: turn this into an implementation plan (`05-implementation-plan.md`) when the owner says so.
