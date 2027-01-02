# Plan: one company in AURA

Status: **approved by the owner 2027-01-01 ("Approved, build with your picks."), as two draft pull requests: server, then
console.** Merging, live settings, the live database and VELVET's own server are the owner's. Each later step (support access,
locks and limits, export, AUREON's console) needs the owner's own yes.

## Goal

A company is one thing in AURA: a team with an Owner, people, a plan and documents, which may have one connected system.
The console shows that on one Companies page.

## User decisions (do not re-ask)

Recorded 2027-01-01.

1. AUREON and AURA stay two separate systems, and AUREON is an ordinary company inside AURA.
2. AURA's two company lists are joined first: a connected system belongs to a team.
3. In the team, the Owner and Admins may use the connected system at the start. An operator can open it to everyone.
4. AURA's staff get into a customer's system only by being in its team. Access for support comes later, by approval.
5. The old email list stops counting for an attached company and is kept, so the way back works.

## Server (`aura_backend/`, branch `claude/one-company-server`)

- Migration `0075`: `workspace_id` (unique, empty for every row today) and `team_access` (`admins` or `everyone`).
- `adaptation/companies.py`: who gets in, the preview, attach, detach, and switching off when the team is deleted.
- `api/admin_teams.py`, Super Admin only: `GET /admin/teams`, `GET /admin/teams/{id}`,
  `GET /admin/companies/{slug}/team/preview`, `PUT` and `DELETE /admin/companies/{slug}/team`.
  `POST /admin/teams` is in `api/admin_platform.py`, where accounts are found by email.
- Every change to an existing answer is additive: a company view gains `workspace_id` and `team_access`.
- None of it needs billing to be on.

## Console (`aura_admin/`, branch `claude/one-company-console`, after the server)

- **Companies** takes the place of Project Factory: Companies, Sources, Blueprints, Drift inbox.
- The list, one company's page, *New company* and *Connect a system*, in English and Arabic.
- The email list page stays for systems that belong to no team. Old page addresses redirect.
- Customers > Workspaces is renamed Subscriptions.

## Order

1. Merge the server. Nobody's access changes: every company is unattached.
2. Merge the console.
3. Make the company VELVET, give it the Team plan, and invite its people.
4. Connect VELVET's system to it, after reading who keeps, loses and gains access.

## Way back

*Disconnect* brings the email list back. The code can be rolled back without the migration: an older server ignores the two
columns, and then the email lists count again. Downgrading to `0074` drops the links.

## A new company's first tools (2027-01-02, branch `claude/company-first-tools`, console only)

Approved by the owner 2027-01-02, after seeing the screens ("Build console screens"). Connecting the first real company showed
that the console had no way from its first snapshot to a first version: *Compile* existed only inside a version that already
existed, and the Drift inbox needs a live one. The server needed no change: `POST .../twin/versions/{version}/compile` with an
empty body makes version 1, with every personal column hidden.

- **Blueprints**, while nothing is live: five steps (read, build, check, approve, go live) with the button for the next one.
- **Running checks** are found again after leaving the page, and checks that a restart stopped say so.
- **Sources, Blueprints and Drift inbox** name their system, and so does *Add source*. The picker sits above these three pages
  and is no longer in the menu. They open the company that was open last.
- **Approvals** say which system a source or a set of tools is for.
- *Run checks again* is not offered on a version that passed (the server answers 409), and the Drift inbox no longer says that
  the live version matches when nothing is live.
- The owner decided that AURA's own app gets no screen for asking a company's system. VELVET's own apps are to ask it, which is
  planned separately.

Manual test, on a company with a snapshot and nothing live:

1. Open the company, then the Sources tab: the heading and the picker name it.
2. Press *Build the first tools*, then *Build the tools*: version 1 appears, and personal columns are hidden.
3. Tick a table under *Allow personal columns* if its tools should show them: that builds version 2.
4. Press *Run the checks*, leave the page and come back: the progress is still there. Nothing may restart AURA meanwhile.
5. Ask for approval, grant it on Approvals (the row names the company), come back and press *Approve*, then *Deploy*.

## Manual test

1. Before connecting: a person on VELVET's email list still opens its system.
2. Open *Connect a system* and compare the three lists with what you expect. Close it: nothing changed.
3. Connect, with *Owner and Admins*. The Owner gets an answer from the system; an ordinary member gets "not found".
4. As a Super Admin who is not in the team, ask the system: "not found".
5. Change to *everyone*: the member gets an answer.
6. Ask it something only your private memory knows: it does not know.
7. Disconnect: the person from step 1 gets in again.

## Out of scope

Support access, locks and limits per company, export, dollar cost per company, AUREON's own console, an app screen for
company chat.
