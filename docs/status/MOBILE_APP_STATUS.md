# Mobile app status

**As of 2026-10-28 (evening), `main` at `2337577`.** Covers the Flutter client `aura_client/` on Android and
iOS:
- talks to the backend's `/api/v3/*`;
- Riverpod for state, `go_router` for navigation;
- Drift for local data, synced through `/api/v3/sync`.

**Re-read against commit:** `b2e14c4` (2026-11-08) for every row dated 2026-11-07 or later (their live checks came first; the re-read confirmed that tree holds what they describe); older rows carry the commit they were checked at. Refresh this line whenever a row is re-verified (audit FSA-120).

Evidence scale and refresh steps: [README.md](README.md). **Last updated 2027-01-02** (what a reply read on the web; any file type in chat, the Library and builds; Changed files while the workspace sleeps, and clearer steps in a Code session; the commit card; sessions on the computer keep going when the connection drops, and say what they wait for; one status for your computer; simpler app screens, steps 1 to 6; the profile page and the notice for a phone that cannot be verified; the agents of a divided coding task; updates that install themselves; phone alerts; plan limits: warning, limit card, uploads paused; approve in a cloud session, the cloud notice; maths formulas; a new chat on every opening; chat sources that were used; model list; chat limit card; before that, chat design polish; see the 2026-12-16 entries below).

## Update 2027-01-02 (what a reply read on the web, branch `claude/web-answer-screens`, draft PR)

Plan: [`web-answer-evidence_plan.md`](../plans/web-answer-evidence_plan.md). TESTED with widget tests, English and
Arabic; not tried on a phone. Needs the server of `claude/web-answer-evidence`; without it replies look as before.

- A reply whose pages did not open shows one notice above the answer. The "1 step needs a look" card, the plan
  notice and "A tool AURA used failed" no longer repeat it.
- The folded line says "Searched the web and read 2 pages · 11 s"; opened, it names each page and how it ended.
- When some pages opened, a quiet line under the sources says which sites did not let AURA in.
- A web page's source card says "opened" or "seen in search only" and opens the page, after showing its address.

## Update 2027-01-02 (any file type, branch `claude/all-file-types-app`, draft PR)

Plan [`all-file-types_plan.md`](../plans/all-file-types_plan.md), draft 2 ([ADR-095](../architecture/095-one-reader-for-every-file.md)).
BUILT, TESTED locally with widget tests in English and Arabic, not run on a phone. It asks the server what it takes, so
against an older server every screen stays as it was.

- **Chat:** the + sheet says any file works and how big. Each file shows what it is, how much of it was read, and what was
  left out. A tap opens **What AURA read**, or says plainly that only the name and details are known and how to get it read.
  Photos go in as files where no model sees pictures. A file still being read is followed until it is done.
- **Library:** every type, several files at once with a line each, and the same type and reading lines on a document.
- **Code:** a build's files show their type and how much was read, and the build waits for one still being read.
- The words are in `lib/core/files/file_words.dart`, one place for all three, in English and Egyptian Arabic.

Tests: `test/core/file_words_test.dart`, `test/chat/chat_files_test.dart`, `test/knowledge/any_file_upload_test.dart`,
`test/engineering_new_project_test.dart`.

## Update 2026-12-31 (Android install link on the website, branch `anas/android-install-link-ijvzxt`, draft PR)

The web app (under the sign-in card, and Settings › Help; not on an iPhone) and `https://web.aureon-ai.tech/us` offer
**Install the Android app**. Both open `/android` on the web service, which sends the visitor to the newest released APK on
GitHub, or to a note on `/us` when there is none ([`app-updates.md`](../guides/app-updates.md)). BUILT, checked by CI, not
seen live or on a phone.

Tests: `test/auth/android_app_link_test.dart`, `login_page_test.dart`, `test/ux/settings_page_test.dart`,
`aura_backend/tests/unit/test_web_android_link.py`.

## Update 2026-12-31 (Changed files and clearer steps in a Code session, branch `claude/changed-files-saved`, draft PR)

Plan [`cloud-edits-and-changed-files_plan.md`](../plans/cloud-edits-and-changed-files_plan.md), draft 2. BUILT, TESTED locally with widget tests in English and Arabic, not run on a phone. It needs the server
part of the same branch; against an older server every screen works as before, apart from the Wake button, which needs the
workspace's id.

- **Changed files** shows the list kept from the last message when the workspace sleeps, with its time, how long it is
  kept and a "Draft pull request" button. A session with nothing kept gets "Wake it and show the files"; nothing wakes by itself.
- **Steps:** "Approved" once the work went on, "Not started" for a step whose earlier one failed, and one plain sentence
  for a failed step with the tool's own words behind "Details".
- **Header:** "Waking the workspace…" and "Has a question".
- **The change isn't done** is its own card, with "Try again", when a turn gave up and changed no file.

Tests: `test/features/engineering/engineer_file_page_test.dart`, `cloud_session_conversation_test.dart`.

## Update 2027-01-01 (AURA's new addresses, stage 4, branch `claude/aura-new-addresses-main`, draft PR)

Plan and the ordered list of live changes: [`aura-new-addresses_plan.md`](../plans/aura-new-addresses_plan.md). BUILT, TESTED
locally, not deployed. **Merge only after stage 3**; merged earlier, the publishing workflows stop and nothing live changes.

- New builds use `aura-api.aureon-ai.tech` and link to `aura.aureon-ai.tech`.
- The web app at `web.aureon-ai.tech` shows a notice with the new address, in English and Arabic.
- `web.` and `console.` can forward to the new names; both switches are off.
- AURA's answers, plans page and policies say AUREON Technologies.

Tests: `test/core/platform/moved_address_notice_test.dart`, `aura_backend/tests/unit/test_web_move_forwarding.py`,
`test_live_addresses_check.py`, `aura_admin/tests/unit/moved-console.spec.ts`.

## Update 2026-12-31 (AURA's new addresses, stage 1, #701, merged)

Plan [`aura-new-addresses_plan.md`](../plans/aura-new-addresses_plan.md). BUILT, TESTED locally with a real web build behind
nginx, not deployed; the new addresses do not exist yet. Nothing uses them by default.

- The web app also answers at `/web/`, with the same rules as `/app/`.
- The app accepts `aura-api.aureon-ai.tech` beside `api.aureon-ai.tech` and treats the two as one server, so a paired computer
  is not told to pair again.

Tests: `test/core/hostd/hostd_paired_server_test.dart`, `test/backend_url_policy_test.dart`,
`test/core/platform/web_base_path_test.dart`, `aura_backend/tests/unit/test_web_two_addresses.py`.

## Update 2026-12-30 (simpler app screens, step 7: real reminders, branch `claude/simpler-app-7-reminders`, draft PR)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md), "Step 7, built". BUILT,
TESTED locally in English and Arabic and against a real Postgres, not tried on a device. Needs the server first (migration
0073), then a new app build. No alert has been seen to arrive on a real phone yet.

- The task sheet has Remind me and Repeat; a task that will alert shows a bell.
- "Remind me" in a chat sets the reminder, and the approval card says when it comes.
- Ticking a repeating task moves it to its next day.
- Local database schema 19: two empty columns on tasks.

## Update 2026-12-30 (errors at once and plain names, branch `claude/desktop-app-fixes`, draft PR)

BUILT, TESTED locally, not run on a phone. From the desktop test, in code the phone and web share: Plan, Approvals, Team, Team chats and a run's steps show an error at once, with "Trying again by itself…" while it is repeated, and a refusal is not asked again. Approvals and Notifications say what an action does ("Run a command") instead of the tool's name. A run without a kept request is named by when it ran. A web link opened while signed out opens its page after sign-in. Plan: [`desktop-app-fixes_plan.md`](../plans/desktop-app-fixes_plan.md).

## Update 2026-12-30 (sessions on the computer keep going, branch `claude/folder-first-app`, draft PR)

Plan: `docs/plans/folder-first-sessions_plan.md`, second draft. BUILT, TESTED locally, not run on a phone; no migration,
no setting.

A turn on the person's computer, started from a phone or the web, now runs on the server (`detach`, ADR-072, as cloud sessions do), so approved work goes on when the connection drops and the app follows it again, also after a restart. A used approval closes its card, and Try again gives the same approval instead of asking twice. A session that ended with a question reads "Waiting for your answer", a held step "Waiting for your OK", and the step count says how many wait. In the modes that ask less, the permission chip reads "Asks on your computer" there, because from a phone every command and change on the computer asks in every mode (ADR-085, unchanged). The page says that the work starts from the last commit, and when the folder is not trusted on the computer.

## Update 2026-12-30 (one status for your computer, branch `claude/computer-one-status`, draft PR)

Plan and checks by hand: [`computer-sessions_plan.md`](../plans/computer-sessions_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. No server change; phones need a new app build.

- The Code page said a computer was online and "isn't connected" at once. It now has one status, and New session shows
  the one step that is left, with "Check again".
- A computer that is not ready no longer turns into "No code" by itself.
- Cloud sessions are named from their first message.

## Update 2026-12-30 (simpler app screens, step 6: Library, Tasks and removals, branch `claude/simpler-app-6-library`, draft PR)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. Needs a new app build on phones. No server or database change.

- Library is Files and Documents. Tasks is one page by date, and a task can be edited.
- Goals, Projects, Automations, Custom agents, the knowledge graph, Engine status, the Feedback list and the hidden Home,
  Life Hub, Calendar, Finance and Health left the phone and the web. Tools stays in the Windows and Linux app. Old addresses
  open the page that took over. Saved records stay on the server, sync, and are in the data download.
- The GitHub token Automations kept on the phone is deleted at the next start.

## Update 2026-12-30 (simpler app screens, step 5: Code in one list, branch `claude/simpler-app-5-code`, draft PR)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. Needs a new app build on phones and the server of the same change.

- Code is one list with four filters over one box. The box names the repository and the place; "Show me the plan first"
  takes the place of New build.
- "Where should it work?" is GitHub, the computer by its name with the one step that is left, or AURA's cloud. A message
  carries the place it was sent for (`place`).
- A session here, in the cloud, in the desktop app and a build share one layout. Pausing, redirecting and the lists of
  runs left the app; old addresses open Code.

## Update 2026-12-30 (simpler app screens, step 4: Settings in eight rows, branch `claude/simpler-app-4-settings`, draft PR)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. Needs a new app build on phones. No new package.

- Settings is the name (Account) and eight rows, with Sign out last. A Team row shows to someone with a team.
- Plan and usage, Permissions and Computers each take the place of two or three pages. Personalization holds the memory
  switch, the memories as sentences, and Skills. Old addresses open the page that took over.
- `CONTACT_URL` sets where Contact us goes.

## Update 2026-12-30 (simpler app screens, step 3: one box, branch `claude/simpler-app-3-box`, #680, merged)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. Needs a new app build on phones, which gains the package `image_picker`.

- One message box with +, who answers, the microphone and live voice. + holds the camera, photos, files, create an image,
  a skill, the repository, and whether this chat may use the person's documents and memory, saved per chat.
- The first screen is one question with four short starts. A started chat has its own name on top.
- The context meter shows from 80 percent. The tools switch and the plan are left to Code.

## Update 2026-12-30 (simpler app screens, step 2: one menu, branch `claude/simpler-app-2-menu`, #678, merged)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. App and web only; needs a new app build on phones.

- One menu holds every chat, with search, the bell, New chat, Code, Tasks and Library. The chat page's own drawer is gone.
- Search (`/search`) finds chats by name and by what was said, files, documents and tasks.
- The Inbox is Notifications. Approval history moved to Settings > Permissions.

## Update 2026-12-30 (simpler app screens, step 1: faults, branch `claude/simpler-app-1-faults`, #676, merged)

Plan and phone checklist: [`simpler-app-screens_plan.md`](../plans/simpler-app-screens_plan.md). BUILT, TESTED locally in
English and Arabic, not tried on a device. App and web only; needs a new app build on phones.

- The Ask Copilot button is gone. "Remind me" is no longer suggested, and saving a task says that no reminder is sent.
- New build offers only the places that can run it. Finished builds stay in the Code list.
- Code sessions open in Code from Chats, the menu and notifications.
- Deleting a memory or a document has Undo; a pasted text is cleared only once it is stored.
- Settings has Permissions, the version and updates, and a launch check (fingerprint, face or passcode) that is off at
  first.
- Phones and the web no longer list this device's own request log as notifications.

## Update 2026-12-29 (the profile page and phones that cannot be verified, branch `claude/profile-and-phone-sign-in`, draft PR)

Plan and phone checklist: [`profile-security-phone-sign-in_plan.md`](../plans/profile-security-phone-sign-in_plan.md).
BUILT, TESTED locally in English and Arabic, not tried on a device. Needs a new app build. The server fix that lets a
real phone in is separate (`claude/play-integrity-app-name`).

- Google is asked to vouch for the phone at sign-in only, not with every request; after a refusal the app waits before
  asking again.
- One notice below the status bar says what is off, with Try again. Nothing tells the person to sign out.
- Profile and security: no developer card, Sign out is whole, and no name is sent to an image service.
- Ask Copilot shows on Inbox, Plan and the Settings menu only.

## Update 2026-12-29 (the agents of a divided coding task, branch `claude/parallel-agents`, draft PR)

Plan: [`parallel-agents_plan.md`](../plans/parallel-agents_plan.md). BUILT, widget tests in English and Arabic,
not tried on a device. Needs a new app build, and shows nothing until the server divides a task
(`AURA_PARALLEL_AGENTS_*`).

- A cloud session's reply has one card for a task that AURA divided: each part, its model, what it is doing and the
  share of the task's limit that is used.
- A tap opens the part: why that model, its files, its work, and Stop for that part alone.
- At the task limit the reply offers Finish the rest or Keep what's ready.

## Update 2026-12-29 (updates that install themselves, branch `claude/deploy-app-updates`, draft PR)

Plan and manual checklist: [`deploy-app-releases_plan.md`](../plans/deploy-app-releases_plan.md). Built and tested locally;
the Android build is left to CI and nothing has updated a real phone. No release has been published yet.

- New versions come from the releases the owner publishes with `deploy_app.ps1`. The Stable and Preview choice is gone.
- Android 12 and later: downloads on Wi-Fi and installs after the person has left AURA, once they have allowed it
  (asked once, after sign-in). Android 11 and earlier still confirm each install.
- Settings › Updates has one switch, *Update automatically*, and says when it last looked and what a ready update waits for.

## Update 2026-12-29 (phone alerts, branch `claude/phone-alerts`, draft PR)

Plan and manual checklist: [`phone-alerts_plan.md`](../plans/phone-alerts_plan.md). Built and tested locally; not run on a
device, and the Android build itself is left to CI. Nothing arrives until the owner sets `AURA_PUSH_ENABLED=true`.

- The phone registers at every sign-in, not only when the app starts. An alert tapped while signed out opens afterwards.
- Engineer > Notifications says whether alerts reach this phone, turns them on, sends a test, and has switches for all
  alerts and for replies.
- An alert that arrives while the app is open is shown with "Open". Android has an "AURA alerts" channel and icon.
- Every kind in the inbox has its own words in both languages and opens the page it is about.

## Update 2026-12-28 (usable plan limits, branch `claude/plan-limits-usable`, draft PR)

Plan and manual checklist: [`usable-plan-limits_plan.md`](../plans/usable-plan-limits_plan.md). Built and tested locally; not
run on a device.

- One line above the message box when 80% of an hour, day or month is used, once for each refill.
- The limit card names the count, the refill time on the phone's clock and what the next plan gives a day.
- Files over the plan: chat goes on and a banner says uploads are paused. Coding tokens have their own usage line.

## Update 2026-12-28 (cloud sessions, branch `claude/cloud-sessions-launch`, draft PR)

Plan and manual checklist: [`cloud-sessions-launch_plan.md`](../plans/cloud-sessions-launch_plan.md). Built and tested locally; not run on a device. Cloud sessions are still off on the server.

- A cloud session's page approves and denies what it waits for (KAN-314): what would run, on AURA's server, until when.
  Approve is offered only when the page can say what would run. Approving on another phone or after a restart works.
- The cloud notice has its text, in English and Arabic. Settings, Code, shows a row to withdraw it to whoever agreed.
- A cloud session can be deleted from its menu. A Free plan is told that cloud sessions come with Pro and Team.

## Update 2026-12-24 (maths formulas, branch `claude/maths-formulas`, draft PR)

Plan and manual checklist: [`maths-formulas_plan.md`](../plans/maths-formulas_plan.md). Built and tested locally; not run on a device.

- LaTeX in an answer is drawn as maths (`core/markdown/math_markdown.dart`, new package `flutter_math_fork`): in the
  chat, its tables, file previews, agent task results and team shared chats, which now also draw the rest of an
  answer's markdown. Wide formulas slide sideways; Arabic lines and Arabic words inside a formula are kept right.
- Prices and code stay text. A formula that cannot be read shows as code; one still being written is a quiet block.
- Reading aloud and screen readers say a formula in words, in English and Arabic.
- The note under a picked model's answer names that model and covers files, memories and personal tools.

## Update 2026-12-24 (a new chat on every opening, branch `claude/new-chat-on-open`, draft PR)

Plan and manual checklist: [`new-chat-on-open_plan.md`](../plans/new-chat-on-open_plan.md). Built and tested locally; not run on a device.

- The app and the web app open on a new, empty chat instead of "Default Workspace", which stays in the list with its
  messages and is no longer listed when it has none. Nothing is stored until the first message.
- On a phone, coming back after 5 minutes away also opens a new chat, unless something in the open one is unfinished.
  Refreshing the web page keeps its chat.
- Home on a phone has "Continue your last chat", which also says when that chat needs approval or was stopped.

## Update 2026-12-24 (sources under a reply, branch `claude/chat-sources-relevance`, draft PR)

Plan [`chat-sources-relevance_plan.md`](../plans/chat-sources-relevance_plan.md). Checked by CI only; not run on a device.

- Only sources the answer cited or used show, with the chat's own files; the rest fold, and nothing shows when nothing matched. Older answers no longer list public articles they never cited.
- "Actions need your OK" shows only while an action waits. The notes about an empty library and missing sources are gone.
- The folded steps line gives the whole wait, and is absent when no tool, search or helper ran.

## Update 2026-12-24 (choosing the model, second version, branch `claude/model-picker-1798113`, draft PR)

Plan: [`chat-model-picker_plan.md`](../plans/chat-model-picker_plan.md). Built and tested locally; not run on a device.

- The model list names each model, who made it and runs it, what it is good for, and whether it can use documents and
  memories. On a wide screen it opens beside the chip instead of from the bottom.
- "Use for new chats too" keeps a choice for chats started later on this device.
- When the picked model cannot answer, a card says why (no longer on offer, at its limit with the time, needs documents)
  and offers "Send with Automatic" or "Pick another model". An answer written without the person's documents says so.

## Update 2026-12-24 (chat limit card and backup notes, branch `claude/chat-backups-1798076`, draft PR)

Plan: [`chat-backups_plan.md`](../plans/chat-backups_plan.md). Built and tested locally; not run on a device.

- A turn refused at a provider's request limit shows "AURA is at its limit for now" with the time, and its
  button wakes then. Older apps show the same row as their usual Retry card.
- An answer from a backup model says so, and says when documents or memories were left out.
- Retry replaces the failed turn in one step; the question no longer shows twice.
- The privacy text names Groq, OpenRouter and Claude.

## Update 2026-12-16 (chat design polish, branch `claude/chat-design-polish`, draft PR)

Plan: the "Polish, second round" part of [`chat-composer-redesign_plan.md`](../plans/chat-composer-redesign_plan.md).
Built and tested locally (`flutter analyze` clean, full `flutter test` run); not run on a device.
The chat box redesign before it (#577) merged on 2026-12-16.

- **One button:** the mic while the box is empty, Send once there is text, Stop while AURA answers.
- **Top bar:** a started chat names its model and repository under the title; tap for settings.
- **Compact steps:** one card, one line per step, joined by a thin line, with a live seconds count;
  trouble stays in its own "needs a look" card after folding.
- **Latest button:** shows when scrolled up during an answer.
- **Changes in view:** a finished file step shows its first changed lines; a Files changed card
  after the answer lists every file with New badges and line counts.

## Update 2026-12-16 (chat box and step messages, branch `claude/chat-box-steps`, draft PR)

Plan: [`chat-composer-redesign_plan.md`](../plans/chat-composer-redesign_plan.md). Built and tested
locally (`flutter analyze` clean, widget tests added); not run on a device, not CI-run.

- **Settings above the box:** an empty chat shows Sources & tools, Model and Repository as chips
  above the message box. Once the chat starts they move behind a settings button in the header
  (a dot when anything differs from the defaults), and the box takes the full width.
- **The box:** + (images, when the server can read them, and documents) at the start; the field;
  the mic and a round Send at the end. The slash menu adds model, sources and repo.
- **Repository per chat:** saved on the device, sent as `repo` with each message.
- **Steps as messages:** each step of a reply is its own small message above the answer, with the
  command it runs or the file it creates or edits (+/− lines, Open the change). Finished steps fold
  into one line; failed steps stay in view. The Code screens keep their own rows.

## Update 2026-12-13 (launch-gap fixes, branch `claude/app-launch-gaps`)

Written for the docs PR that merges after the code PR; evidence is in that PR, nothing was re-run
for this note, nothing seen on a device or live. Plan:
[`production-gaps-2026-12-13_plan.md`](../plans/production-gaps-2026-12-13_plan.md).

- **Tasks** has a route again (owner decision F-8), with side-menu, rail, Settings row and command
  palette entries; the palette's calendar results are removed.
- **Legal links** default to `https://web.aureon-ai.tech/us` (`#terms`, `#privacy`, `#refund`), and
  Settings has a Legal section.
- A **Firebase start-up failure** is shown on the login screen instead of a silent app.
- **Android store release** fails without the signing secrets (`AURA_REQUIRE_RELEASE_SIGNING`, AAB
  step only) instead of falling back to the debug key.
- After **account deletion**, the Firebase user is deleted, and Apple tokens are revoked on iOS/macOS.
- MOB-4 the sign-in form keeps typed text; MOB-6 onboarding copy; MOB-3 Add-memory tooltip; MOB-7
  Usage page restyled with Retry; MOB-8/9 plain localized errors and a live-voice Retry; MOB-11
  input hint/border contrast (dark 4.60:1, light 4.95:1); MOB-12 Goals/Projects app bars.
- An **Ask Aura** pill on the Engineer file view; the Remote Control page is titled **Connected
  desktops**.

**Still open:** the required Assurance suite `mobile-journeys` has never run (owner devices/infra).

## Update 2026-12-13 (tool chips with outcomes, Settings Tools page; branch `Anas/tool-chips-ui-changes-b78491`)

- A chat chip or Code row now appears only for a call the server dispatched or held, and says Running,
  Done, Failed, Refused, Awaiting approval or Not finished. `tool_calls` frames no longer make chips.
- Settings (phone, web and desktop) has a Tools page: what AURA can use here, and where it asks first.
- TESTED locally on Windows: `flutter analyze` clean; `flutter test` 3,349 passed, 9 skipped, 1 failed,
  and that one (a desktop settings assertion that predated the Tools row) passes after the fix.
- Not done: no device run, no screen-reader check, not deployed, no CI run yet.

## Update 2026-12-05 (phone Engineer tab, later phases: blocks, reconnect, joined IDE sessions, projects; branch `anas/aura-ide-phone`)

**BUILT and TESTED locally, client only, not CI-run, not live, not run against a real gateway or IDE.**
Spec `docs/superpowers/specs/2026-12-05-aura-ide-phone-later-phases-design.md`. Coded against the
IDE backend contract (`anas/aura-ide-backend`, sections 2 to 5), which is **not on `main`**: on a
gateway without `/remote/*` each page says so in words and offers nothing it cannot do.

- **Connected desktops and pairing:** `GET /remote/desktops`, a key shown on the phone
  (`POST /remote/pair/keys`, polled), Disconnect, and **Reconnect** for a link left idle.
- **Activity** shows command, test and diff blocks (`blocks` on run rows); an unknown block type is
  skipped. Blocks do not yet show live inside the phone's own Engineer chat.
- **Joined IDE session** (`/engineer-remote-session/:id`): follows the session by long-poll, shows
  messages, steps, output and changed files (tap for the IDE-reported diff), Send and Stop as
  commands, and approvals through the existing approvals banner (`/approvals` + `POST /chat`), never
  as a command. A 409 `link_idle` offers Reconnect; `desktop_offline` says nothing was sent.
- **Projects** (Engineer menu): the IDE's projects with computer, branch, file and session counts, and
  each project's sessions. Read only.

Evidence: see the latest `flutter analyze` / `flutter test` counts in the PR. **Not shown:** following
a live session, an approval round trip, an idle disconnect on a real clock.

## Update 2026-12-05 (phone Engineer tab: alerts, quiet hours, Remote Control status, changes; branch `anas/aura-ide-phone`)

**BUILT and TESTED locally, not CI-run, not live, not run on a device. Client only: the server routes it reads (quiet hours, run diffs, `/host/devices`, session alerts) are the backend session's and are not on `main`.** Spec
`docs/superpowers/specs/2026-12-05-aura-ide-phone-design.md`, plan `docs/superpowers/plans/2026-12-05-aura-ide-phone.md`.
The Engineer menu's **Notifications** and **Remote Control** rows, greyed until now, open real pages:

- **Notifications:** Needs approval, Session finished, Errors and failed tests, and quiet hours
  (start, end, the phone's time zone). Saving sends every switched-off kind back, so billing and
  other alerts the page does not show are never turned on.
- **Push registration (Android only):** `firebase_messaging` behind a small interface; the
  permission prompt is asked when the first session is started, not at launch; unregistered at
  sign-out; a tap on an alert opens the session or build. iOS and web register nothing: the
  repository has no iOS Firebase file or Apple push key. **Whether the live server has push
  configured (`AURA_PUSH_ENABLED`, a Firebase service-account file) was not checked, so no alert is
  proven to reach a phone.**
- **Remote Control** (Engineer menu, and one row under You > Settings on phone and web): paired
  computers with online or offline and last seen, Disconnect. **No Pair button and no key shown on
  the phone**: pairing a computer from the phone needs the computer's own daemon to redeem a key,
  which this change does not build. "Auto-approve file edits" is greyed.
- **Activity** shows `path +A −R` on a file change and opens its diff. The diff is built from what
  the Engineer was asked to change, not read from the computer, and the page says so.

Evidence: see the PR description for the counts. **Not shown:** an alert on a locked phone, the
permission prompt on a device, quiet hours on a real clock at the boundary, screens beside the
design, right-to-left by eye. The Engineer palette is the grey and `#3170DC` one already on `main`
(the owner's choice in the shared contract), not the design's navy.

## Update 2026-12-05 (phone Engineer tab, phase 1 screens; branch `Anas/phone-engineer-phase1-screens`)

**TESTED locally (Windows, Flutter 3.44.6), not live, not run on a device or emulator.** Built on
top of the entry below (which is merged, PR #365):

- **Engineer colours:** every Engineer screen is grey with `#3170DC`; the bottom bar, Copilot and
  You are unchanged, and the Ask Copilot button is hidden on Engineer screens.
- **Engineer home** replaces the history page: code sessions (Active, Earlier, archived on
  request), builds in progress, the computer's state, search, and a menu with everything the tab
  had. Remote Control and Notifications are shown as not available.
- **Session page** (`/engineer-session/:id`): transcript, status, approval card, the folder a send
  works in; it asks before the first reply of a session this phone never ran.
- **New-session sheet** (**+**): a folder on the paired computer or no code, then the first
  message. Cloud is shown as not available.

Evidence: `flutter analyze` clean; `flutter test` 2111 passed, 5 skipped, 0 failed.
**Not shown:** any screen on a device, screens beside the design, right-to-left layout by eye,
screen-reader output. One thing to check on a device: with the wide test font the approval card's
buttons overflow in a 420 px view.

## Update 2026-12-05 (phone Engineer tab redesign, phase 1 in part; branch `Anas/phone-engineer-phase1-build-af322c`)

**TESTED locally (Windows, Flutter 3.44.6), not CI-run, not live, not run on a device or emulator.**
Plan: `docs/superpowers/plans/2026-12-04-aura-engineer-phone-phase1.md` (Tasks 1, 2, 4, 5 and 9).

- **Chat engine:** one reply in flight per conversation instead of one per app; the composer,
  approval card, suggested actions, attachments and Share with team act on a named conversation.
  Three changes a Copilot user can notice (mobile, web and the desktop agent panel): attached images
  now stay with the chat they were attached in instead of following to the next one opened; the
  card of suggested actions shows only in the chat that produced it, and a send in another chat no
  longer clears it; and a reply streaming in one chat no longer locks the others, so one person can
  have several replies being generated at once. The server's per-person limit
  (`user_max_concurrent_generations`) defaults to none.
- **Session summaries** (`features/engineering/data/engineer_sessions.dart`): built; no screen
  shows them yet.
- **Activity** (`/engineer-activity`) and **Cloud workspaces** (`/engineer-workspaces`) pages
  exist; no menu links to them yet, and the Engineer tab still shows both lists itself.
- **Engineer "Projects" are called "Builds"** in English and Arabic.
- **Not built:** the Engineer colours, Engineer home, session page and new-session sheet (Tasks 3,
  6, 7, 8). They wait for the desktop Engineer palette and `AuraUnavailable`, not on `main` on
  2026-12-05.

Evidence: `flutter analyze` clean; `flutter test` 1810 passed, 5 skipped, 0 failed (before the
change, `a2880aeb`: 1761 passed, 5 skipped); `test/ux`, `test/l10n` and the contrast test 258
passed; `flutter build web` succeeded; `flutter build apk --release` succeeded (87.7 MB, signed
with the debug key because this machine has no release signing, never installed). **Not shown:**
any screen on a device, screens beside the design, the by-hand check that an Engineer send leaves
Copilot's chat alone, two Copilot chats answering at once against a real server, screen-reader output, right-to-left layout by eye.

## Update 2026-12-02 (chat UI from the client UX audit, branch `anas/jolly-pasteur-upn4f7`, draft PR #343)

**TESTED locally (Flutter 3.44.6: `flutter analyze` clean, `flutter test` 1719 passed, 4 skipped), not live, not tried on a device.** Findings F1–F8 of a UI/UX audit against Claude's clients:
- **Chat list:** search by title; a menu on every chat to **rename, pin, archive or delete** it; pinned chats in their own section at the top, archived ones in a collapsed Archived section at the bottom (a search looks there too). Titles, pins and archive are **synced across devices** through the existing `conversations` table (migration 0035): a new Drift table (schema 17), `SyncPayloads.conversation`, pull/merge handling in `SyncClient`, and the table added to the sign-out wipe, the key-loss reset and the ADR-032 data-key migration. Two devices that set something on the same chat offline converge on the server's one row (its `conversation_key` merge). Archiving unpins; writing in an archived chat brings it back to the list on every device. Deleting a chat tombstones its title, pin and archive flag too.
- **Messages:** your own message bubble meets WCAG AA (new `userBubbleGradient`); code blocks have a language label and a Copy button and use a real monospace font; the newest answer has Retry even when it succeeded.
- **Composer:** Knowledge / Memory / Tools are one menu in the input row; the sidebar's routing row shows only when the server is unreachable.
- **Not shown:** a real sync between two devices against a live backend (the tests use a mocked server), rendering on a device, screen-reader output.

## Update 2026-12-01 (Engineer projects, Phases 1–8, branch `anas/pensive-edison-9kb8we`, draft PR #334)

**TESTED locally, not CI-run, not live, not tried by a person.** What the app gained:
- **New project** (`/engineer-tasks/new`): a spec, files of any type with a status each, a repository and base branch or none, and where it runs. "This computer" is disabled when no computer is connected.
- **Plan review:** approve, ask for changes, or reject an analyst's plan; a cut-short plan cannot be approved.
- **The task page:** the held push, commit and PR, each approved on its own; the PR link or the ZIP download; Try again on a retryable failure; the step running now ("Step 3 of 7: …").
- **Notifications:** "A plan is ready" and "Project finished / stopped" open the task.
- **Projects:** a plan, its revisions and its build are one row; the Engineer page shows the projects in progress (UX-03).
- **Wide web windows:** the tasks list stays beside the open task (UX-10).
- **Arabic at 360 px:** every project screen is checked by a layout test; two overflows were fixed.
- EN and AR strings.

Flutter 3.44.6 on the Phase 8 head: `flutter analyze` clean, `flutter test` 1,616 passed, 4 skipped. Windows CI ran all 1,608 tests green; its build step fails identically on `main`. **Not shown:** a run against a real server, screen-reader output, and the right-to-left layout by eye on a device.

## Update 2026-11-22 (web app, PR #288, checked on `ee9f9fc`, merged as `aa0a391`)

The Flutter client now also ships as a browser app at `https://web.aureon-ai.tech/app/`, with the
mobile app's structure (Copilot / Engineer / You and every screen the mobile app keeps). Plan and
as-built notes: `docs/plans/client-web-app_plan.md`; runbook: `docs/deployment/web-app.md`.
**TESTED locally, not CI-run, not live, not tried by a person.** Flutter 3.44.6: `flutter analyze`
clean, `flutter test` 1408 passed, 4 skipped (baseline before the change: 1371 passed, 4 skipped).
The merge pushed it to `main` with no CI result (CB-44: Client CI #295 on the PR ended in one second
with no log, as on `main` #293-#294), so the new `build-web` job has not yet run in CI.

Built:
- Links under a sub-path: `/app/invite?token=…` and `/app/desktop-sign-in` now reach the router, and
  invite links include `/app` (they were built without it, which would have been a 404).
- Web identity (manifest, `index.html`, splash), Firebase web options from `--dart-define`, and the
  Firebase JS SDK loaded from our own page so the host's CSP needs no inline script
  (`test/web/web_shell_test.dart` pins its version to `firebase_core_web`'s).
- Not in a browser, so hidden or replaced: chat microphone, `/voice` (goes to the chat), biometric
  unlock, the local daemon page (says to pair a computer in the desktop app). The Google "G" is the
  generic icon on web (the mobile build still fetches it from Wikimedia).
- Wide layout, web only, 840 px or more of content: You keeps its menu beside the open page,
  Engineer shows runs beside the open run, Copilot is centered at a readable width. Phones and
  native builds are unchanged (`test/ux/web_master_detail_test.dart`, English and Arabic).
- Host and deploy: `aura_web` serves `/app/` under its own CSP; `scripts/build-web-app.sh`;
  `web-app-main-channel.yml`; a `build-web` job in Client CI.

Proven here with headless Chromium and a local nginx on the real `aura_web` config (not Docker, not
Railway): the app boots at 1280 and 390 px with no CSP violation, failed request or console error,
with and without a Firebase config; the sign-in click opens Firebase's handler popup; an invite link
opens the app and removes its token from the address bar (`scripts/web-app-smoke.js`).

**Not proven:** a real Google, Apple or email sign-in; the Docker image build and run (no daemon in
the session); the Railway deploy and the two-workflow handover with the desktop installer; Fawry
checkout; Safari and Firefox; Arabic rendering per OS; screen readers; real-network performance
(6 MB `main.dart.js` plus CanvasKit). The manual test checklist has not been run.

**Update 2026-12-30, committing your own changes from a chat (branch `claude/commit-from-chat-app`, draft PR; plan [`commit-from-chat_plan.md`](../plans/commit-from-chat_plan.md), second draft; [ADR-092](../architecture/092-commit-from-the-persons-folder.md); BUILT, TESTED locally on Linux, not run on a phone).** The commit card of a chat that works in a folder on the computer: files, message (which can be reworded), branch, repository, "Commit and push", "Commit only", "Not now". It needs the newer AURA on the computer. A computer that did not answer gets a card with "Try again". Tests: `test/folder_commit_card_test.dart`.

**Update 2026-12-14, automatic agent routing (branch `claude/auto-agent-routing`; plan [`auto-agent-routing_plan.md`](../plans/auto-agent-routing_plan.md), [ADR-079](../architecture/079-automatic-agent-routing.md); needs the server change deployed first).** The chat no longer has a persona picker (header, wide header, drawer): every chat message goes as `agent: "auto"` with the agent that answered last (`previous_agent`), and the composer reads "Ask AURA anything". Each reply's badge names the agent the server picked and the helpers that answered parts ("Finance Advisor, with help from Research Agent"); the step list shows the routing step and each helper live. The fallback banner shows only for a turn that named its persona. Strings in English and Arabic. New tests: `test/auto_agent_routing_test.dart`; the picker's own tests were removed with it.

**Update 2026-11-22 (evening, UTC): the web app is live, published by hand, and observed working for
one Google sign-in; not PROVEN.** Done by the owner's session that day (backlog CB-50; detail and
commands in `docs/deployment/web-app.md`): `https://web.aureon-ai.tech` is in the gateway's
`ALLOWED_ORIGINS` and `AURA_APP_BASE_URL` is set; the gateway's missing `FIREBASE_CREDENTIALS_JSON`
is set (without it every Firebase sign-in was a 401); the Firebase Web app existed, its authorized
domain and Email/Password were added, and the `FIREBASE_WEB_*` repository variables are set; the
`AURA-Web` GitHub trigger is deleted. Published from `main` at `5074875` with `railway up` (Actions
cannot start: a GitHub billing block, not code), and `/app/app-version.json` names that commit. The
smoke test and a signed-out sweep of every route are clean; one Google sign-in reached the app.
Still not done: the manual checklist, Apple (not configured in Firebase), email sign-in tried, any
page behind sign-in checked, the workflow path and the `RAILWAY_WEB_TOKEN` secret, and the fix for
a placeholder-email row that blocked Access role assignment (PR #295, draft).

## Update 2026-11-16 (sign-in review, on `ebe7940`)

A review of how the app signs people in, then fixes for what could be fixed from the repo.
**TESTED locally** (Flutter 3.44.6: `flutter analyze` clean, `flutter test` 687 passed,
4 skipped). Not CI-run, not on a device.

Fixed:
- **No biometric enrolled meant a Google sign-in on every launch.** The saved session (refresh
  token in Keystore/Keychain) was resumed only after a fingerprint or face check, and
  `canCheckBiometrics` is true on hardware with nothing enrolled. The login page now resumes it
  directly when nothing is enrolled, and that includes Linux and Windows, whose device-bound
  desktop session was also never resumed. It does not resume right after the server ended
  the session (F-33's banner stays readable). `test/sign_in_session_test.dart`.
- **Google sign-in did not ask the backend.** `signInWithGoogle` let the user in and the
  `/auth/token` exchange ran on the first API call, so an account the server refuses got in on
  a dead session. `TokenManager.startSession` now runs the exchange at sign-in. A refusal
  (400/401/403) stops the sign-in with its own message (`SignInRefused`). An attestation
  rejection still lets the user in (C1: the app stays usable offline) and shows the "could not
  be verified" banner straight away. Network failures and 5xx let the user in, as before.
- **A sign-in as a different account kept renewing the old account's session.** A refresh
  token left on the device (signed out in the UI, kept for biometric unlock) survived a Google
  sign-in as another account. The local data was wiped for the new account, but `/refresh` kept
  issuing tokens for the old one. `startSession` now revokes the old token when the server
  answers, or forgets it when the server does not.
- **iOS Google sign-in config is wired, values pending.** `Info.plist` now reads `GIDClientID`
  and the callback URL scheme from `ios/Flutter/GoogleSignIn.xcconfig` (included by Debug and
  Release). The two values are empty until the owner creates the iOS OAuth client.
  `ios_release_config_test.dart` checks they match once set. Not built: no macOS here.

Still the owner's: the iOS OAuth client values, the same setup for macOS (plus its keychain
entitlement), the Firebase console check (SEC-08), and Sign in with Apple.

## Update 2026-11-17 (Phase I, same branch)

**TESTED locally**, not released. Turn steps now update in place by `step_id`. Before, every
finished plan step, and the vision step of every image turn, left a spinning "running" row
beside its result. The vision step's `done` shows a check mark. The new `degraded` status (only
OCR could read the image, because the vision model was asleep) shows a warning and the server's
"send it again in a minute" text.

## Update 2026-11-17/18 (Phase V voice language, branch `anas/laughing-hamilton-glfevj`)

**TESTED locally** after merging `main` (Arabic stages 3–4). Flutter 3.44.6: `flutter analyze`
clean, `flutter test` 830 passed, 4 skipped. Not CI-run, not released, not tried on a device.

- Voice language follows the app language (Appearance → Language). An English / العربية toggle
  on the live voice screen overrides it for speech, and the choice is remembered on the device
  (`core/ai/voice/voice_language.dart`). Switching restarts an open session in the same
  conversation.
- The chat mic uses the same choice: only Arabic is sent as a `language` hint, so the server
  auto-detects otherwise.
- On a server still running English-only Whisper, live voice restarts in English and shows a
  localized notice (stage 4's fallback plus the notice). Choosing Arabic again retries it.
- Merge fix: `main`'s `app_en.arb` had lost `hostdPairedToOtherServer` (its committed generated
  code still had it); restored, so `flutter gen-l10n` + `analyze` pass again.

## Update 2026-11-14 (release readiness pass, on `b655421`)

A contract and release audit of the app against everything merged since 2026-10-28. Everything
below is **TESTED locally** (Flutter 3.44.6: `flutter analyze` clean, `flutter test` 673 passed,
3 skipped; backend pytest and legacy unittest, see the PR). None of it is CI-run, deployed or
checked on a device yet.

Fixed:
- **Account deletion (store requirement, Apple 5.1.1(v) / Google Play).** New
  `POST /api/v3/account/delete` (`aura_backend/api/account.py`) runs the operator erasure
  (`erase_account`, shared with `/admin/users/{subject}/forget`) on the caller; it needs
  `{"confirm": "DELETE"}` and refuses scoped daemon tokens and service keys. You → Account →
  Delete account confirms, calls it, then clears the device like sign-out (no final push).
  Erasure also records an erased-at time that `verify_access_token` checks against a token's
  `iat`, so another device's still-unexpired access token cannot sync the account back into
  existence. Known gap: that other device keeps its local copy until it signs in again, and
  signing back in with the same Google account starts a fresh account that its outbox can
  repopulate.
- **Plaintext DB key in Android backups.** The backup rules excluded `app_flutter/.aura_db_key`,
  but `getApplicationSupportDirectory()` is `filesDir`, so the real file `files/.aura_db_key`
  went into cloud backup and device transfer. Both rule files now name it
  (`test/android_backup_rules_test.dart`).
- **Answers withheld by the output guard stayed on screen and synced.** F-31's keep-partial path
  caught the post-stream `safety_violation` frame. The text is now replaced
  (`kChatWithheldText`) before it is queued; a request blocked before any token says so, neither
  with a Retry card (`chat_stream_stop_test.dart`).
- **Live voice died silently at token expiry.** The server re-checks the socket's token every
  60 s and closes with 4401. The socket now renews every 45 s with a token valid for at least
  2 minutes (`TokenManager.getAccessTokenValidFor`), and a server close ends the session with a
  message instead of leaving the screen "listening" (`live_voice_socket_test.dart`).
- **Images over ~3.7 MB got a 413** once vision is on: the flat 5 MB body cap sat under the
  10 MB per image `/capabilities` advertises. With vision enabled the chat routes now allow the
  base64 of `max_request_image_bytes` plus 1 MB (~17 MB with defaults, under nginx's 20 MB).
- **The dead `dev.aureon-ai.tech` preset is gone from release builds** (picker hidden; a saved
  `development` choice reads as production). In debug builds, switching server while signed in
  now asks, then signs out on the old server (revoke + wipe) before switching.
- **iOS:** deployment target 13.0 → 15.0 (the locked `firebase_core` 4.12.1 requires 15.0, so
  `pod install` would fail); `NSFaceIDUsageDescription` (biometric unlock),
  `NSPhotoLibraryUsageDescription` and `NSAppleMusicUsageDescription` (file_picker links both
  pickers; ITMS-90683) added (`test/ios_release_config_test.dart`).
- **Release workflow:** `--build-number=${{ github.run_number }}` (every build was versionCode 1,
  so Play would refuse the second upload); the `backend_url` input goes through `env`, not
  straight into the shell.
- **Release logs:** `debugPrint`, which Flutter does not strip, is silenced in release builds
  (it printed server response bodies).
- **`AuraDialog` buttons** ellipsize instead of overflowing on a 360 px phone.

Still open, needs the owner (cannot be done from the repo):
- **iOS sign-in:** the iOS OAuth client id (`GIDClientID` + reversed-client-id URL scheme), an
  Apple team id (`DEVELOPMENT_TEAM`), an App ID with App Attest, and a macOS build pipeline.
- **Sign in with Apple** (Apple 4.8: Google is the only sign-in). Needs an Apple Services ID and a
  backend token-exchange route; not started.
- **A privacy policy URL** (both stores; none exists in the repo), the Play Data Safety form, a
  web account-deletion URL for Play, App Privacy answers. *2026-12-13:* the app's legal links now
  default to `https://web.aureon-ai.tech/us`; the store forms and a lawyer's review stay the owner's.
- **Android signing:** the `AURA_RELEASE_*` secrets (without them the AAB job skips; *2026-12-13:*
  with `AURA_REQUIRE_RELEASE_SIGNING` the AAB step fails instead) and the Play
  app-signing SHA-1 registered for Google sign-in.
- **Crash reporting:** none is wired; choosing a service is a privacy decision.

Accepted trade-offs from the review of this pass: with vision on, the chat routes buffer up
to ~17 MB before authentication rejects a request (nginx already allows 20 MB on every route on
the VPS; Railway has no nginx); a guarded turn's tool-call and citation metadata stay on the row
(only the answer text was guarded).

Still open in code (lower priority): `confirmation_invalid`, `budget_exceeded` and
`user_concurrency_limit` chat errors still render as "Connection Error" with a Retry card, and
a 429's Retry ignores `Retry-After` (P3); no app-level `PrivacyInfo.xcprivacy`; Play Integrity
uses the classic API's daily quota.

## Summary

**Update 2026-12-20, context meter and daily/hourly limits (branch `context-meter-daily-limits`, draft PR; plan [`context-meter-daily-limits_plan.md`](../plans/context-meter-daily-limits_plan.md); BUILT, TESTED locally, not CI-run, not on a phone).** A ring in the chat's top bar shows how full the last reply's context was; tapping it opens a breakdown with "Start a new chat"; from 80% a warning above the message box adds what the draft would add. The account Usage card shows This hour and Today with refill times; a 402 for an hour or a day says which and when it refills. EN and AR. Nothing shows from an older server.

Every mobile feature is built and most of the core plumbing is tested, but nothing is proven. No
real-device report exists for Android or iOS, and the UX transformation status lists Phase 12
"Mobile UX" as not started.

Client CI has runners again:
- `flutter analyze`: clean;
- tests: 381 passed, 3 skipped;
- the Android CI build fails because the runner runs out of disk.

iOS has no build pipeline. The APK committed to the repo is stale and points at the old
`nip.io` host.

The production backend the app talks to (`aureon-ai.tech`) runs on Railway at current `main`. Its
database was migrated to `0016` on 2026-10-30 (CB-43 resolved), and `/health/ready` is healthy, so
the schema no longer blocks sign-in or sync. No real account has probed either since.

Merged since `dc87beb`, not yet CI-run (CB-44): F-04 client half (approve by `approval_id`,
`a0c1b38`); sync F-07/F-11/F-12/F-13 (`98143ff`, `31608f9`, `19c64f9`, `c5b1924`); the Android
CI disk fix (`5ec27c9`); the failure classifier on every `AsyncValue.error` (#143). The
capability rows below that cite those findings as open describe `dc87beb`; treat them as BUILT
(fixed, unverified) until a Client CI run is green.

## Capabilities

| Area | Status | Evidence |
| --- | --- | --- |
| Sign-in: Google, Apple, email/password (SaaS P1-B) | BUILT and TESTED (`flutter test` 732 passed, `flutter analyze` clean, locally); **not on a device; needs the owner's Firebase/Apple setup** (`docs/deployment/customer-sign-in.md`; iOS/macOS have no `GoogleService-Info.plist`, web has no Firebase options) | `IdentityService` / `FirebaseIdentityService` (`lib/core/auth/identity_service.dart`); login page Apple + email forms; profile verify-email banner. `test/auth/identity_flow_test.dart`, `login_page_test.dart`, `verify_email_banner_test.dart`. Ship only after the subject-preserving import (step 5) |
| Customer screens (SaaS P1-F2) | BUILT and TESTED locally (`flutter test` 802 passed, `flutter analyze` clean, after the F2 review fixes); **not on a device, not deployed** | You → Workspace (switcher, create a team), team settings (members by email, invites with a one-time link, roles, transfer, leave, delete), Plan and usage (receipts; Fawry checkout on web, Windows and Linux, and on macOS only with `--dart-define=DIRECT_DISTRIBUTION=true`; the store builds sell through their store, see the next row), Team chats and Share with team, `/invite?token=` (signed out: token held in memory only), Sign-in methods (link Google/Apple/email), legal links at sign-up (`--dart-define=TERMS_URL/PRIVACY_URL/REFUND_URL`), and a team-owner account-deletion notice. A 402 `plan_limit` in chat is now a See plans row instead of a Connection Error. `test/workspaces/`, `test/auth/linked_accounts_and_legal_test.dart` |
| In-app purchase (SaaS P1-F2b) | BUILT and TESTED locally with a fake store (`flutter test` incl. 11 in `test/workspaces/store_purchase_test.dart`, `flutter analyze` clean), merged with PR #246 on 2026-11-18; **no sandbox purchase on either store, not on a device** | Personal workspace Owner on iOS/Android: Upgrade to Pro at the store's price, binding token from `billing/store-token` passed as `appAccountToken` / `obfuscatedAccountId` (`in_app_purchase` 3.3.1), transactions finished from app start, activation awaited from `GET …/billing`; Manage subscription opens the store's page; no store purchase over a live Fawry subscription and no Fawry buy/cancel for a store one. `lib/features/workspaces/{data/store_gateway.dart,presentation/store_purchase.dart}`; checklist in `docs/deployment/billing-stores.md` |
| Two-step verification (SaaS P1-I) | BUILT and TESTED locally with a fake identity provider (13 new tests in `test/auth/{second_factor,two_step_page,identity_flow,login_page}_test.dart`; the server refuses a raw Google token for an enrolled account, `tests/security/test_google_token_respects_second_factor.py`; `flutter analyze` clean); **not on a device, and TOTP not yet enabled on the Firebase project (owner step)** | Optional authenticator-app code (Firebase TOTP multi-factor, `firebase_auth` 6.7.1) under You → Sign-in methods → Two-step verification; every sign-in method then asks for the code in a dialog (wrong code retried, cancel = signed out, no backend session before the code). No backup codes: recovery is an operator removing the factor in the Firebase console. On Linux/Windows desktop an enrolled account signs in through "Continue in your browser" (the code is asked on the web page); the older Google button is refused for it. Owner steps in `docs/deployment/customer-sign-in.md` |
| Chat | TESTED; defects open | `chat_cutover_test.dart`, `sse_frame_parser_test.dart` are green. F-31 fixed on 2026-10-30 (Stop button, 45s idle timeout, partial answer kept and marked interrupted; `chat_stream_stop_test.dart`, run locally — CI has no runners, CB-44). F-04: an approval replays `userMessages.last`. |
| Voice | TESTED (protocol); BUILT (live, on device) | `live_voice_protocol_test.dart`, `voice_client_test.dart`. GAP-020: speech-to-text is English-only. Live voice on a real device is roadmap M12. |
| Knowledge / documents | TESTED (client) | `knowledge_center_test.dart`. Backend F-14: deleted docs stay searchable. |
| Memory | TESTED, but broken against the server | F-07: the client id (`getDeterministicId`, `memory_repository.dart:171`) does not match the server's. F-13: `sync_payloads.dart` sends `content_enc`. |
| Tasks / calendar / finance / health | BUILT (finance tested) | F-11: health "today" rows collide across devices. F-18 / CB-28 built 2026-10-31 (ADR-032, Option A; TESTED locally, not deployed or CI-run): the agent now writes the same synced rows, so its tasks appear after a sync and it sees the user's own. F-32 fixed on 2026-10-30 for the task card and the health card (`life_hub_contrast_test.dart`, at least 4.5:1 under `AuraThemeV2.light`; `legacy_theme_color_ratchet_test.dart` stops legacy `AuraTheme` colours under `lib/features/` from growing). About 177 legacy uses remain, so other Life Hub screens are not yet checked on the light theme. F-17: fixed in code, untested on a device: insights and the daily briefing compute "today" in the IANA zone the app sends as `X-Client-Timezone` (stored as `users.timezone`, migration 0018; UTC when absent). | |
| Account data key and multi-device encryption (ADR-032) | TESTED locally (`test/data_key_crypto_test.dart`, 16 tests; full suite 529 passed, 3 skipped; `flutter analyze` clean); not deployed, not CI-run | The app fetches the account data key (`GET /api/v3/keys/data`) during a sync and moves local data off the per-device key: re-encrypts every row, queues the rows for upload through the outbox, and then retires the device key. The move resumes if the app is killed partway, and the app keeps working on the device key while offline. Every device of an account now shares one key, so another device's rows no longer trigger the `beforeOpen` key-loss wipe. **The server holds this key: the synced fields are not zero-knowledge any more.** |
| Offline sync (data only; no model on device) | TESTED (outbox); broken end to end | Outbox tests are green. F-11: pull is skipped when push fails. F-12: the cursor comes from the app clock. F-13: memory rows are rejected forever. |
| Auth and sign-out | TESTED | 2026-11-16 (TESTED locally): a saved session is resumed without a prompt when no biometric is enrolled; the backend exchange runs at Google sign-in and a refusal stops it; a sign-in as another account revokes the old refresh token (`test/sign_in_session_test.dart`). `5153394`: revoke and wipe on sign-out. F-33 and F-34 fixed on 2026-10-30 (TESTED locally, not proven): a 401 followed by a refused refresh ends the session and the router shows login, keeping local data (`test/ux/session_expiry_test.dart`); sign-out asks first. Switching backend: a signed-in user is asked to confirm, then signed out with the normal revoke and wipe before `setEnvironment()` runs (`backend_environment_page.dart`; corrected 2026-11-18, the earlier note here was stale). |
| Device attestation | TESTED (unit) | Play Integrity (`IntegrityAttestationPlugin.kt`) and App Attest (`AppAttestPlugin.swift`), with backend tests green. F-09: until 2026-11-16 any account could skip attestation through `/desktop/login`; that route is now for operators only, like `/web/token` (owner decision; TESTED locally, not deployed). |
| Account deletion | TESTED locally (2026-11-14) | `POST /api/v3/account/delete` + You → Account → Delete account; `test/account_deletion_test.dart`, `tests/unit/test_account_self_deletion.py`. Not deployed. |
| Push notifications | BUILT, TESTED locally on Android (2026-12-29); no alert seen on a phone; iOS OPEN | See the 2026-12-29 entry at the top. iOS has no `GoogleService-Info.plist` and no Apple push key |
| Accessibility / i18n | BUILT; TESTED locally (F-36 foundation 2026-10-30; Arabic 2026-11-17), not CI-run (CB-44), not device-checked | `design_system_contrast_test.dart`, `test/ux/`, `test/l10n/`. Every `IconButton` has a tooltip (`icon_button_tooltip_test.dart`). **Egyptian Arabic UI (Arabic plan stage 2):** 1,131 keys in `app_en.arb`, all translated in `app_ar.arb` (parity, placeholder and not-copied checks in `test/l10n/arabic_locale_test.dart`); Settings → Appearance → Language (System / English / العربية), persisted and sent as `X-Client-Language`; `ar` without region so digits stay Western; Cairo bundled as the Arabic font fallback; dates via locale skeletons, calendar week starts Saturday in Arabic; code panes, terminal, diffs and chat code blocks stay LTR, chat messages and the composer take their own direction. Hard-coded `Text('...')` literals under `lib/features`: 209 → 28 (ratchet). `rtl_layout_test.dart` now renders the real Arabic strings. Not done: iOS/macOS translated permission prompts (need `.lproj` entries added in Xcode), live voice now sends the app language (stage 4, falls back to English if the server is still on `tiny.en`). Screen-reader output, Arabic glyph shaping and the translations themselves have not been checked by a native speaker on a device. Plan: `docs/plans/arabic-language_plan.md`. |
| Android release (APK/AAB) | BUILT; not currently built in CI | See below |
| iOS release (IPA) | OPEN | No CI, no team ID, Google sign-in config missing (below) |

## Build, release and verification

- **Client CI:**
  - `analyze-and-test`: green (381 passed).
  - `build-android`: fails with "No space left on device" at Gradle `mergeJavaRes` (runs #142,
    #143).
  - `build-windows`: red, but non-gating.
- **`release-apk.yml`:** run by hand, defaulting to `https://aureon-ai.tech`. Pinned to Flutter
  3.44.6 on 2026-10-30, the same as Client CI (it floated on `stable`; GAP-044); not run since. It has succeeded once, on 2026-08-19, and that artifact has expired.
  Without the `AURA_RELEASE_*` secrets the AAB falls back to debug signing.
- **Committed APK: removed from the index on 2026-10-30** (F-29 / CB-13 / F-37). It was 72 MB,
  predated `5153394` and had `https://169.58.188.43.nip.io` baked in. The three 5 MB
  `scratch_test_*.tmp` files went with it. Both stay in git history (shrinking clones needs a
  history rewrite, an owner decision). Install builds come from the `release-apk.yml` artifact;
  `aura_client/releases/` and `*.apk` are now ignored, and `repo-hygiene.yml` fails a PR that
  tracks one again.
- **Backend URL:** fixed at build time, plus a runtime switch between allowlisted presets
  (`aureon-ai.tech`, `dev.aureon-ai.tech`). `dev.aureon-ai.tech` no longer resolves in DNS.
- **iOS:** no CI job and no IPA workflow. `scripts/deploy_client.sh` builds an IPA on macOS only.
  There is no `DEVELOPMENT_TEAM`. Bundle id `com.auraai.auraClient`, iOS 15 (raised from 13 on 2026-11-14 for `firebase_core`).

## Open issues (most severe first)

1. **F-11, F-13, F-12 (High).** Sync stalls on one bad row; the memory payload key and id are
   wrong; the cursor can skip rows.
2. **F-04 (High).** Approving a tool call replays the wrong message.
3. **F-07 (High).** Memory forget and chat delete never reach the server.
4. **F-31 (High).** Fixed on 2026-10-30 (TESTED locally). It is not proven until someone runs it against the live keepalive stream.
5. **F-32 (High).** Light-theme contrast: the task and health cards are fixed. The rest is held by a ratchet test.
6. ~~**F-09 (Medium).** Attestation bypass.~~ Closed in code on 2026-11-16: desktop sign-in is for operators only (ADR-011 amendment). Not deployed or CI-run.
7. **F-36 (Medium).** Foundation built on 2026-10-30 and TESTED locally (analyze clean, 513 passed /
   3 skipped). It is not proven. Still open: a screen-reader pass on a real device (R4.6 acceptance),
   extracting the remaining features' strings, and an Arabic locale. **2026-11-17:** strings extracted (ratchet 209 → 28)
   and the Egyptian Arabic locale built (Arabic plan stage 2, `docs/plans/arabic-language_plan.md`), TESTED locally, unmerged.
   **F-33 and F-34** fixed on 2026-10-30, TESTED locally
   only (CI has no runners, CB-44), not proven on a device:
   - F-33: an expired session ends and routes to login; the Memory page shows its error state
     and failed or unconfirmed deletes; screens render failures through `AuraFailure`, pinned by
     `test/ux/no_raw_error_text_test.dart`.
   - F-34: settings sub-pages are pushed (back returns to You); task and conversation deletes
     have Undo (the delete is deferred until the snackbar closes, so nothing reaches the sync
     outbox or the server for an undone delete); sign-out asks for confirmation.
8. **Release hygiene.** GAP-044, the `build-android` disk space, the stale tracked APK.
9. **iOS, new (code-read only).**
   - `GIDClientID` and the Google URL scheme are wired from `ios/Flutter/GoogleSignIn.xcconfig`
     (2026-11-16), but the values are empty until the owner creates the iOS OAuth client. Until
     then Google sign-in on iOS fails.
   - ~~`NSFaceIDUsageDescription` is missing~~: added on 2026-11-14.
10. **`mobile-journeys` Assurance suite never run** (2026-12-13): it is a required suite and needs
    owner devices or infrastructure.

**Fixed on PR #185 (TESTED locally: analyze clean, 430 passed / 3 skipped; not merged):**
F-11 (pull runs even when push fails; outbox records attempts and last error, Drift schema 13),
F-12 (server-side cursor), F-13 (memories sent as `fact_enc` under a UUID, pinned by
`test/fixtures/sync_payload_contract.json`), F-07 (memory forget and chat delete reach the
server), F-04 (approvals carry the server's `approval_id`; older builds cannot confirm held calls
until updated), and the `build-android` disk fix (Client CI run 145 green).

**Fixed since 2026-10-26:** F-05 sign-out (`5153394`). Backend fixes F-02 and F-15, now live on
Railway.

**PR #143** (classify errors on every `AsyncValue.error`): open since 2026-09-28. It merges
cleanly, but its CI runs died during the old runner outage, and it has not been re-run since.

## Changed since 2026-10-15

- 2026-12-20, `claude/chat-answer-sources` (draft PR): an answer's sources show as one card per file or document with its title (no ids), a copied `【source=…】` label shows as a tappable [n], sources the answer did not use fold under "N more read, not used", one "About this answer" row and sheet replaces the stacked notices, and on a phone the files and meter buttons are icons only. Older saved answers get the same cards from their citations. English and Arabic. `test/chat/answer_sources_test.dart`; not tried on a phone.
- 2026-12-20, `claude/chat-files-in-context` (draft PR): the chat's + menu offers "Attach file" when the server keeps chat files (ADR-082); a files button in the chat header opens "Files in this chat" (how each file is read, remove, also save to Knowledge); a line under each answer says which files were read. English and Arabic. `test/chat/chat_files_test.dart`; not tried on a phone.

- `5153394`: sign-out revokes the refresh token and wipes the Drift user tables, the outbox and
  the cursor. It is the only `aura_client` commit in that window.
- Backend changes that matter to mobile: `2d42388` (role re-resolved on refresh) and `19244e6`
  (memory decay).
- 2026-12-13, `claude/app-launch-gaps`: Tasks route, legal links, Firebase start-up error, release
  signing gate, Firebase/Apple clean-up after deletion, MOB-3/4/6/7/8/9/11/12 (see the 2026-12-13
  update at the top).
- 2026-12-13, `claude/simpler-app-layout`: menu cut to Inbox, Chats, Code, Plan, Library; Inbox page and
  badge for approvals; Plan and Library tab hubs; Code tabs and New sheet; Settings in six groups; old
  addresses redirect (see `docs/plans/simpler-app-layout_plan.md`). Not yet analyzed or tested.

## Next steps

1. Free disk in `client-ci.yml` `build-android` so Client CI is fully green. Then enable branch
   protection (CB-02).
2. Re-run CI on PR #143 and merge it. Check F-33 session-expiry routing on a device against a
   revoked refresh token.
3. Fix the memory id and the `fact_enc` key together, then make sync push per-mutation and let
   pull run even when push fails (F-13, F-11). Then F-07.
4. The client half of F-04. F-31's Stop button and idle timeout are done.
5. Pin Flutter in `release-apk.yml` (GAP-044) and run it. Delete the stale APK and `.tmp` files.
   Make `setEnvironment()` revoke and wipe.
6. **iOS:** fill in `ios/Flutter/GoogleSignIn.xcconfig` (the iOS OAuth client), a team ID, and
   a macOS CI job that produces the first IPA.
7. Commit a real-device report for Android and iOS: sign-in with attestation, chat, live voice,
   and two-device sync. Do the Firebase console check (SEC-08) at the same time.

## Unverified

- No device or emulator was run. Rendering, screen readers, contrast and biometrics are inferred
  from code.
- The iOS sign-in failure is inferred from code.
- Play Integrity and App Attest end to end against production.
- The Firebase auth providers (SEC-08).
