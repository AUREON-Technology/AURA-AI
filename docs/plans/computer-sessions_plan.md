# Code sessions on your computer, started from the phone

Owner report 2026-12-30: the phone's Code page said the computer was online and "isn't connected" at the same time,
Computer was greyed out in New session, and one computer was listed twice. Design page: private, in the owner's Claude
account ("Computer sessions fix"), with every state in English and Arabic.

## User decisions (do not re-ask)

1. 2026-12-30: "Build both drafts": two draft pull requests, the server's pairing fix first, then the phone and
   Windows app fix.
2. The designs on the page are approved: one status with one next step on the phone, and file access that can start with
   AURA on Windows.
3. Merges and app builds are the owner's.

## What was wrong

"Online" came from the Windows app's Remote Control heartbeat. "Connected" came from the host daemon (`aura_hostd`), the
program that works on files, which had stopped. Nothing started it again, and nothing said which of the two was missing.
Pairing the same computer again always made a second link: the phone listed it twice, and the computer published its
sessions under the new link while they belonged to the old one, so every update was a 404.

## Draft 1: the server (`aura_backend`)

- `link_with_key` reuses the link when the same phone and computer pair again: same account, device name, platform and
  phone name (`DeviceLink.same_pair`). The id, the age, the projects and the sessions stay; "last seen" is refreshed.
- With copies made before this change, the oldest is reused. The others stay until the person disconnects them: a copy
  is never deleted by itself.
- The limit of ten links now counts only new ones, so a full account can still pair a computer it knows. A refusal at
  the limit leaves the key unspent.
- No migration, no new route or field. App versions already installed work unchanged.

**Accepted:** two computers with the same name and system on one account share one entry. The daemon's own id cannot
tell them apart, because it changes each time the daemon signs in. The app sends no phone name today, so two phones on
one account also share a computer's entry; both already see every link of the account.

## Draft 2: the phone and Windows app (`aura_client`)

No server change: it works with the server as it is.

**Phone and web**

- One answer for the computer (`features/engineering/data/computer_status.dart`): Ready, No folder shared yet, Phone
  control is off, File access is off, Offline, No computer paired. The Code page, New session, the Engineer chat's bar
  and an open session all use it.
- New session names the computer, shows the one step that is left with "Check again", and asks again each time it opens.
  A computer that is not ready no longer turns into "No code" by itself: Start waits for a choice.
- A cloud session is named from the first line of its first message.

**Windows**

- "File access" is the name people see for the host daemon, in place of "Host daemon", "Grant Access" and `aura_hostd`.
- The first Start asks once whether file access starts when AURA opens. Stop keeps it off until Start is pressed.
  Settings > Remote Control has the switch. Closing AURA still does not stop file access, and the switch says so.
- Settings > Remote Control and the pairing dialog list the three things a phone needs: file access, control from the
  phone, a shared folder. Each has its own button.
- How and when file access last ended is kept on the computer and shown while it is off (`core/hostd/file_access.dart`).
- When a saved path points at another copy of the daemon than the one that came with the app, the app offers its own.

**Not here:** the Computers page (step 4 of the simpler app) and the New session sheet's rebuild (step 5), which takes
this status over. The daemon itself (`aura_hostd`) is unchanged. Its advanced page keeps some technical words.

## Checks by hand

Draft 1, once it is live:

1. On the phone, Connected desktops: disconnect every entry but one for your computer.
2. Get a new pairing code on the phone and enter it on the same computer. Expected: still one entry.
3. Start a session on the computer. Expected: it shows on the phone and keeps updating.

Draft 2, with a new Windows app and a new phone app:

4. In the Windows app, press Stop, then Start in Settings > Remote Control. Expected: it asks once whether file access
   starts when AURA opens. Choose Always.
5. Restart the computer and open AURA. Expected: File access says "On, starts with AURA" with no press.
6. On the phone, open Code. Expected: your computer's name with "Ready", and its folders in New session.
7. Press Stop on Windows, then New > session on the phone. Expected: "File access is off" with the step to press Start,
   and nothing is picked for you. Close and open AURA: it stays off.
8. Press Start, then "Check again" on the phone. Expected: "Ready", and the computer is picked.
9. Turn "Allow control from my phone and the web" off. Expected on the phone: "Phone control is off".
10. Close AURA and stop file access first. Expected on the phone, after about two minutes: "Offline".
11. Start a cloud session. Expected: it has the name of your first message.
12. Do steps 6 to 8 once in Arabic.
