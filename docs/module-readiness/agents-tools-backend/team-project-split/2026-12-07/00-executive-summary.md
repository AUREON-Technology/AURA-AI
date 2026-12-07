# Team project split: summary

Status: PLAN. Requirements and nine owner decisions recorded (`02-...`, `03-...`). No code, no readiness verdict.

The owner's flow: an admin submits a project PDF and ticks who takes part; the AI proposes one task per participant; the admin reviews and publishes; each participant chooses one task from a shared pool (it leaves the pool for others) and works on it in a completely separate space with the AI, which picks the agent from the project type; members can return tasks, deliver output, and take another if one is free; the admin sees status and delivered output, never the chat.

Key finding: ADR-034 keeps agent runs and chats per person, so a new team-scoped entity (in Postgres, via migration) is needed for the pool and the claim. Claiming must be atomic. Code projects depend on the Engineer, which is off by default.

Six questions remain (membership changes, PDF limits and language, notifications, plans, assembling results, a second PDF).
