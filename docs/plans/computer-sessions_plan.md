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

Its own pull request, after this one. No server change.

## Checks by hand (after draft 1 is live)

1. On the phone, Connected desktops: disconnect every entry but one for your computer.
2. Get a new pairing code on the phone and enter it on the same computer. Expected: still one entry.
3. Start a session on the computer. Expected: it shows on the phone and keeps updating.
