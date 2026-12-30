# Plan: simpler app screens

Status: **approved on 2026-12-30** (the owner said "Build with your picks" to the design page "Simpler AURA app").
Step 1 is built and tested locally in English and Arabic; the checks on a real phone below are still open. The other
steps follow, each in its own draft pull request. Scope: the phone app and the web app, which share these pages.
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
