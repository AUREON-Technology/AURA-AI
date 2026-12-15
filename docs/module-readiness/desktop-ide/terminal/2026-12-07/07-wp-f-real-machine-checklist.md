# Terminal — WP-F real-machine checklist (Windows 11 and Linux)

Status: **ready to run, not run.** Nothing below has been observed on a real machine. Until a person
fills this in, the terminal stays "built, tested headless, not proven" everywhere.

Why a person: the default test suites use a fake PTY on Linux. Real ConPTY, a real Linux desktop, a
machine without `perl`, an IME, real fonts and real frame time cannot be reached from CI or from a
headless container. Plan row: `05-implementation-plan.md` → WP-F. Requirements: `06-…matrix.md`.

**Time:** about 90 minutes per machine. **People:** one, with a clean Windows 11 PC (or VM) and a
Linux desktop (Ubuntu 22.04+ or similar; X11 or Wayland, say which).

## 0. Before you start

**Build under test.** Must contain PR #481 (merge `1b7a8ac5`). Any `main` at or after `bec49af8` does.

| | Windows 11 | Linux |
|---|---|---|
| Get it | Run `AURA-Desktop-Setup.cmd` from https://web.aureon-ai.tech/desktop-ide/install (installs the newest `main` build) | Build from source (`flutter build linux` in `aura_client/`, `dart compile exe bin/aura_hostd.dart` in `aura_hostd/`) or a `desktop-v*` tar.gz **only if** it is newer than `1b7a8ac5` |
| Confirm the build | Apps & features → AURA shows `3.0.1-main.<sha7>`; write the sha down and check it is at or after `bec49af8` on `main` | `git rev-parse --short HEAD` of the checkout you built from |
| Daemon | Bundled; start it from the Host panel | `aura_hostd run` in a terminal outside the app, or the Host panel's Start |

**Record first** (copy into the result file): OS + version, desktop environment / display server (Linux),
CPU/RAM, app build sha, who ran it, date, shell in use (Windows: `powershell.exe` 5.1 is expected, D-4).

**Pair and grant.** Sign in to the app, pair the daemon (Host panel). Then grant a scratch folder as
**trusted**:

```bash
aura_hostd grant <scratch-folder> --trust
aura_hostd roots
```

**Scratch folder contents** (create it fresh; call it `wpf`):

| File | Windows (PowerShell) | Linux (bash) |
|---|---|---|
| `big.txt`, about 50 MB | `1..500000 \| % { "line $_ " + ('x' * 90) } \| Set-Content big.txt` | `seq 1 500000 \| awk '{print "line " $1 " " "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}' > big.txt` |
| a git repo with one commit | `git init; "a" > a.txt; git add .; git commit -m init` | same |

Check `big.txt` is 45–55 MB. Have a stopwatch (phone is fine) and Task Manager / `top` open.

**Marking results.** For each row write PASS / FAIL / N/A, and for FAIL or anything odd, one line of what you
saw (screenshot if it helps). A row that you could not run is **NOT RUN**, never PASS.

## 1. The checks

Rows 1–10 are the plan's. Rows 11–16 were added for the multi-terminal work (WP-C) and the fixes found
while building it. "Covers" names what the row would let us mark as proven.

### Start, size, exit

**1. Shell starts in the folder; width follows the window** — FR-007, FR-001
1. Open the `wpf` folder as a workspace; open the Terminal tab. A shell starts by itself.
2. Print the working directory: `pwd` (Linux) / `Get-Location` (Windows). **Expect:** the `wpf` folder.
3. Print a ruler wider than the panel: Windows `("1234567890" * 20)`; Linux `printf '1234567890%.0s' {1..20}; echo`. Note where it wraps.
4. Print the width the shell thinks it has: Windows `$Host.UI.RawUI.WindowSize.Width`, Linux `tput cols`.
5. Drag the window narrower, then wider; repeat step 4 each time.
**Expect:** the number changes with the window and matches the visible columns; no wrap in the wrong place.
Also note the width **immediately after the terminal first appears** (before any resize): it should already match.

**2. Exit code and Restart** — FR-002
1. Type `exit 7`. **Expect:** the banner "Session ended (exit code 7)." and a Restart button.
2. Press Restart. **Expect:** a working shell again, same tab, old screen still above.

### Text

**3. Arabic and mixed Unicode** — FR-006, UX-002
- Windows first: `[Console]::OutputEncoding = [Text.Encoding]::UTF8` (otherwise the shell's own code page turns Arabic into `?`
  and that is **not** this app's bug; D-4).
1. Print a lot of Arabic so frames split mid-letter:
   - Windows: `1..20000 | % { "مرحبا بالعالم $_ — mixed text ✓" }`
   - Linux: `for i in $(seq 1 20000); do echo "مرحبا بالعالم $i — mixed text ✓"; done`
2. **Expect:** no `�` (replacement characters) anywhere in the scrollback. Scroll through, especially around the middle.
3. Paste Arabic text from another app into the prompt and run `echo <paste>`.
4. With an Arabic keyboard layout or IME (Windows: Win+Space; Linux: ibus/fcitx or an XKB Arabic layout) type `echo مرحبا`.
**Expect:** letters appear, Enter runs it, output matches. Note any reordering or missing letters: the grid is left-to-right by design
(UX-002), so Arabic runs may look reordered by the terminal's own rules; record what you see, mark FAIL only for lost or corrupted letters.

**4. Interactive programs** — V-3
| | Windows | Linux |
|---|---|---|
| Ctrl+C on a foreground job | `ping -t 127.0.0.1`, then Ctrl+C | `ping 127.0.0.1`, then Ctrl+C |
| Full-screen / pager | `git log` (pager), arrows, `q`; Python or Node REPL if installed | `vim a.txt` (type, `:wq`), `less big.txt` (page, `q`), `top` (`q`) |
| Prompt input | `Read-Host "name"` | `read -p "name: " x; echo $x` |
| Copy / paste | select text with the mouse, copy, paste into the prompt | same |
**Expect:** each works, the screen is restored after the full-screen program quits, Ctrl+C returns to the prompt.

### Processes and storage

**5. No orphans after close or quit** — FR-001
1. Start a background child: Windows `Start-Process ping -ArgumentList '-t','127.0.0.1' -WindowStyle Hidden`; Linux `sleep 1000 &` (and `sleep 1001`).
2. Close that terminal's tab (the × on the tab). Check processes: Windows `Get-Process ping`; Linux `pgrep -a sleep`.
3. Open a new terminal, start the same child again, then **quit the whole app** (including the daemon if it was started by the app), and check again.
**Expect:** after the tab close the shell is gone (note whether the **background** child survives: write it down either way, it is what the
daemon does today and we want to know); after quitting the app no `aura_hostd`-spawned shell remains. Record exactly what is left.

**6. Scrollback is restored and not stored in plain text** — SEC-001
1. Print a unique marker: `echo SECRET-MARKER-<six random characters>`. Wait 5 seconds.
2. Quit the app completely and reopen it, same workspace. **Expect:** the last screen is back, as an ended session.
3. Find the database: `aura_db.sqlite` in the OS **Documents** folder (path from `getApplicationDocumentsDirectory`; on some Windows PCs the
   Documents folder is redirected to OneDrive). Also look for `aura_db.sqlite-wal`.
4. Search for the marker:
   - Windows: `findstr /m /c:"SECRET-MARKER" "%USERPROFILE%\Documents\aura_db.sqlite*"` (adjust the folder if redirected)
   - Linux: `grep -c -a SECRET-MARKER ~/Documents/aura_db.sqlite*`
5. **Positive control** (proves the search works): search the same files for the **name of your scratch folder** (`wpf`-something unique). It *should* be found.
**Expect:** marker **not found**; control **found**. If the control is not found, the search was wrong and the row is NOT RUN.

### Terminals (WP-C)

**7. New, switch, close, and the cap** — FR-003, FR-005
1. Press **+** (tooltip "New terminal"). **Expect:** a second tab "Terminal 2", active, with its own shell. Type a different command in each; outputs must not mix.
2. Switch between tabs by clicking. **Expect:** each keeps its own screen.
3. Close the active tab with its ×. **Expect:** a neighbouring tab becomes active.
4. Open terminals until there are **8**. Press **+** once more. **Expect:** a ninth tab opens, shows
   "This workspace already has as many terminals open as it can hold. Close one, then try again.", and has a Restart button.
   The eight others keep working.
5. Close one of the eight, then press **Restart** on the refused tab. **Expect:** it now starts a shell.

**11. Double-click on "+"** — the id collision found by Windows CI (N-3)
Double-click **+** as fast as you can, several times, in a fresh workspace. **Expect:** every click that is accepted gives its own tab and
its own shell; typing in one never echoes in another; closing one leaves the rest alive. (This is the Windows-only failure CI caught; Linux is a sanity check.)

**12. Last tab and no respawn** — FR-003
Close every tab. **Expect:** "No terminal is open in this workspace." and a **New terminal** button; **no** shell appears by itself, also after switching to
another workspace and back, and after resizing the window. Press **New terminal**: a shell starts.

**13. Workspace removal and switching** — FR-004, Q-2
1. With a long-running job in workspace A (`ping -t` / `sleep 1000`), open workspace B. **Expect:** A's job is **still running** (check processes).
2. Remove workspace A (Workspace manager → remove). **Expect:** A's shells are gone (check processes); its terminals and saved screen are gone; B is untouched.
3. Re-add A. **Expect:** a fresh first shell starts by itself once.

### Trust, language, accessibility, speed

**8. Revoking trust** — SEC-002, D-2
1. With two terminals open: `aura_hostd untrust <scratch-folder>`.
2. **Expect:** both open terminals keep working. Open a **new** terminal: **expect** "Workspace is not trusted. Trust it in the daemon settings to use the terminal."
3. Read the Host panel's wording for the folder. **Expect:** nothing says revoking trust closes running terminals. Copy the text you read into the result.
4. `aura_hostd trust <scratch-folder>` to restore.

**14. Arabic UI** — UX-002, FR-003
Switch the app to Arabic. **Expect:** the tab strip is mirrored (first tab at the right edge, **+** at the left), tab × buttons do not overlap the labels, the
tooltips are Arabic ("تيرمينال جديد", "اقفل التيرمينال"), the terminal grid itself stays left-to-right. Try the cap message in Arabic too (row 7 step 4).

**15. Screen reader** — UX-001 (evidence for the disclosure in `DESKTOP_APP_STATUS.md`)
Windows: Narrator (Win+Ctrl+Enter). Linux: Orca. Focus the terminal and run a command. **Record what is announced**; expected: nothing useful for the grid,
tab strip and buttons announce their tooltips. This is a finding, not a pass/fail: it tells us what the disclosure must say.

**9. Bulk output** — NFR-001, G-05
1. Run `cat big.txt` (Windows `Get-Content big.txt` is slow by design; use `type big.txt`, or `cmd /c type big.txt`).
2. Start the stopwatch when Enter is pressed. While it prints, try to resize the window, click another tab, and move the mouse over the tab strip.
3. Record: **time until the prompt returns**; whether the window **froze** (no response to clicks/resizes) and for **how long** (seconds, best guess);
   peak memory of the app (Task Manager / `top`) before, during, after.
4. Afterwards scroll up: **expect** the last ~10 000 lines are there and nothing is garbled.
Headless numbers for comparison (Linux container, JIT, not a real window): about 1.2–1.8 ms of notifier work per frame, 50 MB in 17–23 s, memory +55 MB.
**Pass bar:** none agreed yet (NFR-001 says "target still to be agreed"). Proposal to accept or change: the window answers a click within 1 second at any
point during the output. Say which way you judge it.

**10. Linux only: no `perl`** — N-1
Use a machine or container image with no perl (a minimal image), **or** temporarily hide it: `sudo mv "$(command -v perl)" "$(command -v perl).off"` and put it back afterwards
(`sudo mv ….off …`; note some tools need perl, so restore it right after this row). Open the Terminal.
**Expect:** the message "The terminal needs perl, which isn't installed or isn't on your PATH. Install the "perl" package, then restart the terminal."
(not the generic "Couldn't start the terminal"). Install perl, press Restart: a shell starts.

**16. Daemon not running** (quick look, not a requirement)
Stop the daemon, open the Terminal. **Expect:** "aura_hostd is not running. Start it from the Host Daemon panel, then press Restart." Start the daemon from the Host panel, press Restart: a shell starts. The banner under the terminal must read "Couldn't start the terminal." (not "Session ended.") until Restart succeeds. Note anything else it shows.

## 2. Result file

Copy this table into `docs/reports/desktop-ide-terminal-real-machine-<date>.md` (new file; do not edit old reports), under a header with the facts from §0.

| # | Check | Windows 11 | Linux | Notes / evidence |
|---|---|---|---|---|
| 1 | Folder, width follows window | | | |
| 2 | Exit code, Restart | | | |
| 3 | Arabic output, paste, IME | | | |
| 4 | Ctrl+C, full-screen, copy/paste | | | |
| 5 | No orphans (tab close; app quit) | | | |
| 6 | Restored; marker not in DB; control found | | | |
| 7 | New / switch / close; 9th refused; Restart | | | |
| 8 | Untrust keeps live terminals; panel copy | | | |
| 9 | 50 MB `cat`: time, freeze length, memory | | | |
| 10 | No perl (Linux only) | n/a | | |
| 11 | Double-click "+" | | | |
| 12 | Last tab: empty state, no respawn | | | |
| 13 | Switch keeps shells; removal ends them | | | |
| 14 | Arabic UI strip | | | |
| 15 | Screen reader: what was announced | | | |
| 16 | Daemon not running | | | |

## 3. After the run (what changes, and only then)

Send the filled table back (or commit it). Then, row by row, and **only for rows marked PASS on that OS**:

- `04-gap-and-risk-register.md`: G-01, G-06, G-03, N-1, N-2, N-3 move from "FIXED in code" to "VERIFIED on <OS>".
- `06-…matrix.md`: FR-001/002/003/004/005/006/007, SEC-001/002, NFR-001, UX-001/002 get the row number as evidence.
- `docs/status/DESKTOP_APP_STATUS.md`: rows 126 and 136 and the "Unverified: Interactive terminals" line, per OS.
- `05-implementation-plan.md`: WP-F "Done" with the report's path.
- A FAIL becomes a gap with the report line as its evidence, fixed test-first like the others.

A row that is NOT RUN, or that passed on one OS only, stays unproven on the other; the status docs say so per OS.
