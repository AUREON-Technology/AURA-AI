# Plan: simpler app screens

Status: **approved on 2026-12-30** (the owner said "Build with your picks" to the design page "Simpler AURA app").
Steps 1 to 4 are merged (#676, #678, #680, #682). Step 5 is #687. Step 6 is built and tested locally in English and Arabic.
The checks on a real phone below are still open. Step 7 follows in its own draft pull request. Scope: the phone app and the web
app, which share these pages. The Windows and Linux app keeps its own pages, and the operator console is not touched.

## Goal

The app opens on one box, finds every chat in one menu, keeps three places (Code, Tasks, Library), and shows only
what works. Pages that repeat another, or that cannot be used, go.

## User decisions (do not re-ask), 2026-12-30

| Choice | Decision |
|---|---|
| What goes | Goals, Projects (the list under Plan), Automations, Tools on phones and web, the knowledge graph, Engine status, the Feedback list, the Ask Copilot button and pages with no way in. Saved goals and projects stay in the database and in the data download. |
| Custom agents | No new ones. Saved ones keep working. |
| Menu or bottom bar | The side menu stays. |
| Earlier decisions that change | The five menu places (2026-12-13) become three. The chips above the box (2026-12-16) and the always-visible context meter (2026-12-20) move inside. |
| Reminders | The words change in step 1. Real reminders are built last. |
| The website | Gets the same change. |
| How | Seven steps, one draft pull request each. Merges and app builds are the owner's. Saved goals, projects and agents are counted and shown before the removals of step 6. No saved record is deleted from the server. |

## Steps

| Step | What | Needs |
|---|---|---|
| 1 | Fix what is broken | App only |
| 2 | One menu with every chat, search and what needs you | App only |
| 3 | One box: +, model, dictation and voice inside; switches saved per chat | App, one server field, a camera package |
| 4 | Settings in eight rows | App, two server fields |
| 5 | Code in one list; the server respects the place chosen for a build | App and server |
| 6 | Library, Tasks and the removals | App only |
| 7 | Real reminders | Server, database and app |

## Step 1, built

| Fault | Now |
|---|---|
| "Remind me" never reminded | The first screen suggests adding a task. The approval card and the message after it say that no reminder is sent. |
| The Ask Copilot button lost what was typed after its first use | The button is gone from every page. |
| New build started on Cloud for people who may not use it | Only a place that can run it can be chosen, with the reason for the other. With no place, it cannot be sent and leads to connecting a computer. |
| Permissions had no button on a phone | A row in Settings > Account, and a link in the permission mode sheet. |
| Stopping an answer was listed as "Request failed" | Phones and the web list the server's notifications only. The Windows app still lists its own log, without stopped answers. |
| Finished builds left the Code list | They are under Earlier, with the sessions, newest first. |
| Code sessions opened from Chats lost their assistant and folder | They carry the Code icon in Chats, Recents and "Continue", and open on their Code page. |
| One tap deleted a memory or a document | Undo, as for tasks and chats. A pasted text is cleared only once it is stored. |
| Updates and the version could not be found | Settings > Help. An iPhone and the web show the version alone. |
| A fingerprint prompt at every opening | A switch in Settings > Account, **off at first, also for people who were asked until now**. It accepts the phone's passcode, and the phone confirms who it is before the switch changes. |
| Rows that led nowhere | Computer daemon is gone from phones and the web, and so are the two fixed switches on Remote Control. |
| The "changes haven't reached the server" banner had no button | Try again. |
| The usage limit notification opened model costs | It opens the page with what is left. |

Smaller choices taken here: Back after sending a build returns to where it was started. The welcome tour and the
Engineer notice still name old places; they change with steps 2 and 4, when the new names exist.

## Real phone checklist for step 1 (needs a new app build)

1. Close AURA and open it. It opens without asking for a fingerprint.
2. Settings > Account: switch on "Ask who it is when AURA opens". The phone asks once. Close AURA and open it: it asks.
   Cancel: the sign-in page offers "Unlock AURA". On a phone with only a passcode, the passcode works.
3. Tap "Add a Task" on the first screen, send it and approve. It says it was saved to Tasks and that no reminder is sent.
4. Start an answer and stop it. The Inbox shows no error about it.
5. Open a Code session from Chats and from the menu. It opens in Code, with its folder.
6. Code > New > Build with no computer connected: Cloud and the computer each say why, and it cannot be sent.
7. Delete a memory and a document, and press Undo. Delete again and wait: it is gone after a refresh.
8. Settings > Account > Permissions opens. So does "Default and saved rules" in the permission mode sheet of a chat.
9. Settings > Help shows the version, and on Android the update switch.
10. Repeat 2, 6 and 9 in Arabic, and with the largest text size.

A version already installed keeps working: nothing on the server changes in this step.

## Step 2, built

One menu holds every chat. App only; nothing on the server changes.

| Before | Now |
|---|---|
| Two drawers: the menu with 8 recent chats, and a list of all chats behind an icon in the chat | One menu with every chat: what needs you, pinned, working, failed or stopped, then by day, and the archive folded at the end |
| Five places: Inbox, Chats, Code, Plan, Library | Three: Code, Tasks, Library. The chats are the menu itself. A wide window's rail has Chats, Code, Tasks, Library, Notifications and Settings |
| The Inbox, with a count of held approvals only | Notifications, from a bell in the menu. The number counts everything that waits: held approvals, code sessions, builds and skills. A dot is unread news. The menu button carries a dot too |
| Search found pages, not chats | Search finds chats by name and by what was said, files, documents and tasks. On a wide window Ctrl+K finds chats by name too |
| A menu button on every chat row | Touch and hold (or right-click) for rename, pin, export, archive and delete |
| Approval history inside the Inbox | A row in Settings > Account > Permissions. The desktop IDE keeps its page |

Smaller choices taken here:

- "Needs you" names three things and links to the rest. A chat that waits is listed there once, not again under its day.
- Archive and delete close the menu, so that Undo is not hidden under it.
- The search reads the newest 5,000 messages on this device, since they are encrypted there and cannot be searched by
  the database. Nothing typed in the search is sent; only the list of file names is asked of the server.
- Letters that Arabic writers use for each other (أ and ا, ة and ه, ى and ي) match.
- The checkpoint of a chat, a developer's tool, stays on the website only.
- "Use my documents" left the old drawer; step 3 put the same switch behind +.
- Tasks still has Goals and Projects as tabs until step 6.

### Real phone checklist for step 2 (needs a new app build)

1. Open the menu with the button and by swiping from the edge. Every chat is there, by day.
2. Touch and hold a chat: rename it, pin it, archive it, press Undo. Delete one and press Undo.
3. Open the search from the menu. Type a word that was only said inside a chat, a file's name and a task's name.
4. Ask for something that needs your approval in one chat, then open another. The menu button has a dot, the menu names
   it under "Needs you", and Open leads to its card.
5. Press the bell. Back returns to the page you were on.
6. Settings > Account > Permissions > Approval history opens.
7. Repeat 1 to 3 in Arabic, and with the largest text size.

## Step 3, built

Everything a message needs is in one box. App, and one field from the server.

| Before | Now |
|---|---|
| A logo, a greeting, three cards and a card for the last chat | "What can I help with?", four short starts and one line, "Continue: ...". A start puts its opening words in the box, ready to finish |
| A row above the box (sources and tools, model, repository), which moved to the title and a settings sheet once the chat started | The box holds +, who answers, the microphone and one round button. It is the same before and during a chat |
| + with images and a document; skills, repository and switches in three other places | One + sheet: Camera, Photos, Files, create an image, a skill, the repository, My documents and My memory |
| Knowledge, memory and tools switched off for every chat at once, until the app closed; a retry switched them on again | Saved with each chat on this device, and a retry keeps to them |
| The agent that answered last and the model as the title | The chat's own name, New chat, and three dots with the context, the files, Share and Export |
| The context meter on every started chat | Only from 80 percent, and always under the three dots |
| Live voice under the three dots, whether or not the server had it | A button in the empty box, only when `GET /api/v3/capabilities` says `voice.live`. The microphone goes when `voice.notes` is false |
| The permission mode above every box | Only when it is not Ask first. Settings > Permissions holds the usual one |

New package: `image_picker` 1.2.4, for the phone's camera and photo library. Photos are asked for at 2,048 pixels and
JPEG quality 85, so they fit the server's limit and a HEIC photo arrives as one it can read. Android needs no new
permission, because the system's camera app takes the picture; iOS asks once.

Smaller choices taken here:

- The Windows app's AI panel keeps its row of chips with the tools switch and the plan, since it works on code. The Code
  box keeps both too, until step 5. The plan leaves ordinary chats; one already chosen for an old chat still applies.
- Where the server keeps files in the chat, Files puts them there. "Also save to Knowledge" is in the chat's files list,
  and `/document` still adds one straight away.
- "Who answers?" shows two models and the chosen one; the others are behind More models. "How Automatic chooses" stays,
  folded at the end.
- On a phone the sync mark shows only when something is not saved on the server.
- If Android closes AURA while its camera is open, that photo is not brought back; the person takes it again.
- On a wide window + and the model open as a panel beside the button.

### Real phone checklist for step 3 (needs a new app build)

1. Open the app. Tap "Explain something": the words are in the box and the keyboard is up.
2. Press +, Camera, and take a photo. Ask about it. Refuse the camera permission once on an iPhone: a message says what to
   check.
3. Press +, Photos, and pick two photos at once. Press +, Files, and add a PDF.
4. Turn My memory off in one chat. The + has a dot; another chat still has it on. Close the app and open it: the first
   chat still has it off.
5. Tap Automatic, pick another model, and send a message.
6. Use the microphone, then type a few words after what it wrote.
7. The round button is live voice in an empty box only if the server has it, and Send once there is text.
8. In a started chat, the three dots show the context, the files and Export. Share shows in a team workspace.
9. Repeat 1, 3 and 5 in Arabic, and with the largest text size.

An installed older version keeps working: the server only adds `voice` to its answer. A new version on an older server
shows the microphone and no live voice button.

## Step 4, built

Settings is the person's name and eight rows: Plan and usage, Personalization, Appearance and language, Notifications,
Permissions, Connected apps, Help, and Sign out. App, and two fields from the server.

| Before | Now |
|---|---|
| Six groups, and Account under the name with a Profile page behind it | The name opens Account: name, email, password, sign-in methods, the launch check, the data download and the deletion. Sign out is the last row of Settings |
| Role, language and time zone typed by hand in the profile | Gone. Appearance sets the language and the phone reports its own time zone |
| Plan, Code usage and Usage, three pages | Plan and usage: messages this hour, today and this month, storage, and how much of the text allowance is used. A comparison of Free, Pro and Team |
| Memory in Library, with kinds, a filter and an extract form | Personalization: one switch for every new chat, what AURA remembers as plain sentences to edit or remove, Clear everything, and Skills |
| Permissions, Code preferences and the cloud notice in three places | Permissions: how new chats ask, the rules by what they do, what was allowed and refused, sharing code, and the rest folded under Advanced |
| Remote Control and Signed-in computers, the same computer in both | Computers: each computer once, with Stop phone control and Sign out, and three steps to add one |
| Feedback and Engine status rows | Help: Contact us, the policies, the version and updates. Both pages stay until step 6 but no row opens them |

Two switches that nobody could move are gone with the old Remote Control page ("Remote control is on" was a state drawn as
a switch).

Old addresses open the page that took over: `/profile`, `/memory`, `/usage`, `/analytics`, `/desktop-devices`,
`/engineer-preferences`, `/settings/workspace`, `/settings/connections`, `/settings/code` and the Library tabs `memory` and
`skills`. The Windows and Linux app keeps `/profile` and `/engineer-preferences`.

Server, additive and with no migration:

- `GET /api/v3/auth/desktop/devices` rows gain `link_id`: which paired computer a sign-in belongs to, noted when the
  desktop app pairs or reports that it is on. Null until then.
- `GET /api/v3/plans` rows gain `cloud_sessions`.

Smaller choices taken here:

- Someone with a team has a ninth row, Team. Anyone else finds "Create a team" in Account.
- Automations sits under Connected apps until step 6 removes it.
- Memory and Skills left Library in this step, because both now have one home.
- The server has no edit for a memory, so an edit forgets the old words and saves the new ones. If the new ones are
  refused, the old ones are saved again.
- Signing a computer out also stops its phone control. A sign-in the server cannot place yet is listed under "Also signed
  in" until AURA is opened on that computer; the same name is not taken as proof.
- The comparison shows no prices, so it reads the same in a store build. Prices stay with the buy buttons.
- Tokens are shown as a share, never as a number. A team keeps its list of members.

### Real phone checklist for step 4 (needs a new app build)

1. Open Settings. Eight rows under your name; the plan row says what is left today.
2. Open Plan and usage. Compare the numbers with the ones in the console.
3. Open Personalization. Add "I prefer short answers", edit it, remove it and press Undo. Turn Use my memory off, open a
   new chat: + shows My memory off. Turn it on again.
4. Open Connected apps, Computers. Your PC shows once. Open AURA on the PC first if it shows twice.
5. Press Stop phone control on the PC, then pair it again. Press Sign out: the PC asks to sign in.
6. Open Permissions. Pick another way of asking, then open a new chat and check the chip above the box.
7. Open Help, Contact us: the website opens at its contact part.
8. Sign out from the last row, and sign in again.
9. Repeat 1, 3 and 4 in Arabic, and with the largest text size.

An installed older version keeps working: the server only adds two fields. A new version on an older server lists every
sign-in under "Also signed in" and leaves the cloud code line out of the comparison.

## Step 5, built

Code is one list and one box. App, and one field from the app to the server. **Merge step 4 (#682) first.**

| Before | Now |
|---|---|
| Three tabs (Sessions, Projects, Activity), a computer line, a New button with a sheet of three kinds, then a second sheet | One list of cards with All, Needs you, Running and Done, over one box: "What should AURA work on?" |
| "New session", "New build" and "Describe by voice", each with its own form | The box, with two pills: the repository and the place. "Show me the plan first" is a switch in the place sheet, off by default and remembered |
| "Your computer", "Cloud", "No code" | "Where should it work?": GitHub, your computer by its name with the one step that is left, AURA's cloud. "No code" is an ordinary chat |
| Four layouts for a session here, in the cloud, in the desktop app and for a build | One: the name, how it stands and where it works on top, and the same box below, with Stop as its round button |
| "Engineer" and "analyst" in the words of the app | "AURA". The consent notice keeps its wording, because it is versioned |
| The computers, GitHub, Projects and Cloud workspaces each a row or a tab | The ⋮ menu, with Search, archived sessions and Stop everything. Projects and Cloud workspaces show only to those who have them |

Old addresses open the page that took over: `/engineer-activity`, `/engineer-runs`, `/engineer-subtasks`, and, except in the
Windows and Linux app, `/engineer-tasks`, `/engineer-tasks/new` (with the plan switch on), `/engineer-tasks/describe` and
`/engineer-agent-activity`. A failed run's alert and an agent's approval alert follow them.

Server, additive and with no migration: a turn and a build carry their **place** (`github`, `desktop`, `cloud`). Before, the
server guessed from whether a computer was on, so a session for a GitHub repository could run on the person's computer.
`POST /api/v3/chat` takes `place` (`github` or `desktop`; a cloud session's turn is known by its session); `POST /api/v3/agents/tasks` takes `delivery.target = "github"`. Without them the server
works it out as before, with one difference: a build sent as "cloud" stays in the cloud even while a computer is on.

Smaller choices taken here:

- Until a place is picked it is the computer when that is ready, and GitHub otherwise. A picked place stays picked when it
  stops working: the pill shows a warning and Send opens the sheet with the missing step.
- An open session can move between GitHub and the computer, not to the cloud.
- A plan for the cloud may start with no repository; the result is a ZIP then. The base branch field is gone on the phone.
- A repository is copied into a cloud session from its ⋮ menu; it does not start by itself.
- Pausing, resuming and redirecting a run left the app. A message sent while AURA works still steers it, and Stop stops it.
- The lists of runs by day and of tool calls left the app. A run's steps still open from the desktop app's lists, and the
  server's routes stay.

### Real phone checklist for step 5 (needs a new app build)

1. Open Code. Your sessions and builds are one list; try the four filters.
2. With AURA closed on the PC, open the place pill: it says what is missing. Start AURA there and press Check again.
3. Pick a folder of the PC, write a small task and send it. The session says the folder and works in it.
4. Pick GitHub and a repository while the PC is on, and ask what is in its README. It reads GitHub, not the PC.
5. Turn on "Show me the plan first", add a file and send. The plan waits for you under Needs you; approve it.
6. Pick AURA's cloud with a test account: the first message is sent by itself. With another account it says it is coming.
7. While something runs, press the round Stop. Then try Stop everything in the ⋮ menu.
8. Open an alert about a build and one about an approval.
9. Repeat 2, 3 and 5 in Arabic, and with the largest text size.

An installed older version keeps working, apart from the difference named above. A new version on an older server works too:
the older server ignores `place` and guesses as it does today, and refuses only a plan sent to GitHub.

## Step 6, built

Library, Tasks, and the pages that go. App only: no server or database change. **Merge step 5 (#687) and the desktop app
fixes (#688) first.**

| Before | Now |
|---|---|
| Library with four tabs: Knowledge, Agents, Tools, My files | Two: Files, what AURA made, as pictures; Documents, what you gave it, as one list. Search and + in the bar |
| Knowledge opened on two forms, a search box and a token budget, with the documents under them | The documents first. + uploads a file or takes pasted text. "Find a passage" looks inside them |
| A document said "v1 · active" and "Always in context (CAG)" | It says "Read in every chat", that there is no room for that, or that the safety check held it back |
| Tasks as the first of three tabs, with a category filter, a Google sync button and its log | One page: Overdue, Today, This week, Later, No date, and Done folded away. A tap opens a task to change its title, note, day and time, or to delete it |
| A failure to read the tasks had no way out | It says so, with Retry |

Pages that left the phone and the web, and where their old addresses open now:

| Gone | Opens |
|---|---|
| Goals, Projects (the list under Tasks) | Tasks |
| Knowledge graph | Library, Documents |
| Custom agents, the Feedback list | Settings > Personalization |
| Automations | Settings > Connected apps |
| Tools | Permissions. The Windows and Linux app keeps the page |
| Engine status | Settings |
| The hidden Home, Life Hub, Calendar, Finance and Health | Chats, as before |

An alert that an agent was paused opens Notifications.

**What was saved.** Counted on 2026-12-30 from the size of the production tables, before anything was removed: no goals, no
custom agents, no agent schedules, and a few projects. Nothing is deleted from the server. Goals, projects, calendar,
finance and health records still sync, and are in the data download. A saved custom agent keeps working.

Smaller choices taken here:

- The GitHub token that Automations asked people to type is deleted from the phone at the next start. GitHub is connected
  under Connected apps.
- Google Tasks sync has no button. Its code and tests stay, because it can come back once Google approves the permission.
- A new task gets the medium priority and the personal category, and an old one keeps its own. No page shows either.
- The files AURA made this month are no longer counted on the Files page. The storage and how long files are kept are.
- The chat runs only the tasks it suggests. Suggested events, expenses and health records had no page and were refused already.
- The chart package `fl_chart` left with Finance and Health.
- The server still serves insights, the knowledge graph and the two analysis routes. No app calls them.

### Real phone checklist for step 6 (needs a new app build)

1. Open Library. Files shows what AURA made, as pictures. Open one, then download one from its ⋮ menu.
2. Tap Documents, then +. Upload a PDF. Add another by pasting text. Both appear, and AURA uses them in a chat.
3. In a document's ⋮ menu choose "Read in every chat", then delete a document and press Undo.
4. Tap "Find a passage" and look for a word that is in one of them.
5. Open Tasks. Press +, write a title, pick a day and a time, and save. It is under the right heading.
6. Tap it, change the title and the day, save. Tick it: it moves to Done. Open Done and untick it.
7. Ask AURA in a chat to add a task, approve, and press View tasks.
8. Open a web link you saved before to Goals, Knowledge or Automations: it opens the page in the table above.
9. Repeat 1 to 6 in Arabic, and with the largest text size.

An installed older version keeps working: the server did not change.

## Step 7, built

A task can alert the person at its time, and come round again. Decision record:
[ADR-091](../architecture/091-task-reminders.md).

| Before | Now |
|---|---|
| A task had a time and nothing happened when it came | "Remind me" in the task sheet: an alert on the phone at that time. The row shows a bell |
| A task happened once | "Repeat": Never, Every day, Every week, Every month. A tick moves it to its next day and says which |
| "Remind me" in a chat saved a task with no alert, and said so | The approval card says when AURA will remind you, and approving sets it |
| | Notifications lists "Reminder: water the plants", and the alert opens Tasks |

**Server and database.** Migration 0073 adds four empty columns and two small indexes to `tasks`; nothing saved changes. The
gateway looks for due reminders every 30 seconds. There is no new address and no new package.

Smaller choices taken here:

- The alert on the lock screen says "You have a reminder" and not what it is, the rule every AURA alert follows.
- Quiet hours hold a reminder's alert back like any other. It still shows in Notifications.
- A reminder comes at the time the task is due. An earlier one ("remind me an hour before") can be asked for in a chat, and
  the sheet shows it.
- A task with no time asks for one when the reminder is switched on.
- There is no separate switch for reminders in the Notifications settings; "All alerts" covers them.
- The wording is "on your phone", not "on this phone", because the website sets reminders too.
- The app asks to send alerts when the first reminder is set, and says so when the phone refuses them.
- The planner is now told the person's date and time, so "tomorrow at 9" is the right day.

### Real phone checklist for step 7 (needs the server first, then a new app build)

1. Open Tasks, make a task for three minutes from now and switch on "Remind me". Allow alerts when asked. The row has a bell.
2. Close the app and lock the phone. The alert comes within half a minute of the time, and a tap opens Tasks.
3. Open Notifications: "Reminder:" and the task's name are under Updates.
4. In a chat, write "Remind me tomorrow at 9 to call the bank". The card says tomorrow at 9:00. Approve it and look in Tasks.
5. Make a task that repeats every day and tick it. A line says when it comes back, and it stays in the list.
6. Switch the reminder off on a task and see that nothing comes.
7. Set quiet hours around now and repeat 1: nothing on the lock screen, and the line is in Notifications.
8. Repeat 1 and 4 in Arabic.

An older app on the new server works as before. A new app on an older server keeps the reminder and no alert comes.
