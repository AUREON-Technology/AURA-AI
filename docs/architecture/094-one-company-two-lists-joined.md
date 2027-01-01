# ADR-094 — A connected system belongs to a team (amends ADR-086, decision 5)

**Status:** Proposed 2027-01-01 (built, not run against the live platform) · **Amends:** [ADR-086](086-blueprint-companies.md) · **Reads with:** ADR-034 (team workspaces), ADR-019 (one project per install) · **Decided by the owner:** 2027-01-01 · **Plan:** [`one-company_plan.md`](../plans/one-company_plan.md)

## Context

AURA had two ideas of a company that did not know each other. A **team workspace** (ADR-034) has an Owner, Admins and
members, invitations, a plan, usage and its own documents. A **blueprint company** (ADR-086) has the connected system, and its
own list of email addresses typed by a Super Admin. A person in VELVET's team was not in VELVET's system, and one who left the
team stayed in the system. A question to the system ran in the person's own scope: their private memory could be used and
their own allowance paid. Any Super Admin could ask any company's system.

## Decisions

1. **The team is the company.** A connected system may belong to one team, and a team has at most one. Two columns on
   `aura_adaptation_companies` (migration 0075) hold the link and who in the team may use it.
2. **The team decides who gets in,** read on every request. The operator picks *Owner and Admins* (the start) or *everyone in
   the team*. The system's old email list stays stored and counts for nothing while it is attached.
3. **A platform role opens nothing.** On an attached company a Super Admin who is not in the team gets the same `404` as a
   stranger. Access for support, with the customer's approval and an end time, is a later step with its own decision.
4. **A question to the system is the team's turn.** It uses the team's documents and, on the Team plan, the team's allowance; it
   reads and writes no private memory. The company's team wins over the `X-Aura-Workspace` header. On Free each person's own
   allowance still pays (owner rule, 2026-12-28).
5. **Nothing changes until an operator attaches a company,** and they see every address that keeps, loses or gains access
   first. The change carries the `seen` value of that list; if the people moved in between, it is refused with `409` and nothing
   happens. Detaching works the same way and brings the email list back.
6. **Everything that goes wrong closes the door.** A deleted team switches its system off before anything is erased, and leaves
   its id behind, which then lets nobody in. That is why the column has no foreign key: `ON DELETE SET NULL` would reopen the
   old email list. If the switch-off fails, the team is not deleted.
7. **A company with no team, and the original project `p0`, work exactly as before.** `p0` cannot be attached.

## Alternatives rejected

- **One new table for both.** It would move live rows, members and every foreign key at once, for the same result.
- **Copying the team's people into the email list.** Two lists drift: someone who leaves the team keeps the system.
- **Attaching every company in the migration.** Merging would change who gets in, with nobody having seen the list.

## Consequences

- A downgrade to 0074 drops the link, and every company goes back to its stored email list. Look at those lists first.
- A Super Admin still sees a company's settings, blueprints and sources on the admin routes; what they lose is asking its
  system for data. Connecting, checking and approving stay operator work.
- Isolation is still inside one process and one database (ADR-086, consequences). No company is isolated by the database itself.
- A chat started in private and continued with the same session id on a company's route brings its own earlier messages with
  it. They are the same person's, and no one else sees them.
