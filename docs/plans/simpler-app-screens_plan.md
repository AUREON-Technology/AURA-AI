# Plan: simpler app screens

Status: **approved on 2026-12-30** (the owner said "Build with your picks" to the design page "Simpler AURA app").
Step 1 is merged (#676). Step 2 is built and tested locally in English and Arabic. The checks on a real phone below are
still open. The other steps follow, each in its own draft pull request. Scope: the phone app and the web app, which share these pages.
The Windows and Linux app keeps its own pages, and the operator console is not touched.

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
| 4 | Settings in eight rows | App, one server field |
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
- "Use my documents" left the old drawer; the same switch is in "Sources & tools" until step 3.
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
