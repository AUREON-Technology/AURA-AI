# Client UI design-conformance evidence run (WP-01) — 2026-12-06

**Result: PARTIAL, and far short of the exit criteria.** Only the screens reachable *before sign-in* were captured: the web sign-in set (16 captures), the Windows desktop sign-in (4 widths), and a JavaScript-off check of the web shell. **None of the 18 targeted IDE designs and none of the 6 phone designs were captured**, because no test backend and no test account were available (see section 7). Finding UI-002 therefore stays **open**: none of the IDE or Engineer screens may be called "proven" on the strength of this report.

Nothing under `aura_client/`, `aura_hostd/`, `aura_backend/`, `aura_admin/` or `aura_web/` was changed. The only files added are this report and its images.

## 1. What was tested

| Item | Value |
|---|---|
| Branch / commit | `client-ui/wp-01-evidence` at `2d47f788` (`origin/main`, merge of #436); the register was written at `31f73450` |
| Toolchain | Flutter 3.44.6 (stable), Dart 3.12.2 — the CI pin |
| `flutter analyze` (aura_client) | **No issues found** (30.5 s) |
| `flutter test` (aura_client) | **2395 passed, 5 skipped, exit 0.** The register's baseline at `31f73450` was 2396 passed, 4 skipped; the branch has moved, so the numbers differ slightly |
| Windows | Windows 11 Pro 10.0.22631.6199, 31.8 GB RAM. `flutter run -d windows --profile --dart-define=BACKEND_URL=http://localhost:8000` (profile build: no debug banner; release builds refuse a localhost URL by policy) |
| Backend for the desktop app | **None.** Nothing listened on `localhost:8000`, `8080` or `3000`. The app showed its sign-in screen and nothing past it |
| Web | Live `https://web.aureon-ai.tech/app/`, **signed out**, viewed in the Claude built-in browser (Chromium, emulated viewport 1280×800 and 390×844 with a mobile user agent) and, for JavaScript off, in installed Chrome 157 driven by `playwright-core`. No form was submitted and no credential was entered |
| Android phone | **No device attached** (`adb devices` empty). The `Pixel_7` emulator was started; see section 7 |
| Linux | Not captured (no machine or VM) |
| Cloud / push / server-run flags | Not applicable (no backend) |

Evidence levels: **SEEN-WIN** = seen in the real Windows desktop app on this PC. **SEEN-WEB** = seen on the live site in a browser with an *emulated* viewport (not a physical phone). **NOT CAPTURED** = nothing was observed and nothing is claimed.

Image notes: the built-in browser returns screenshots scaled to 800×500 (1280 viewport) and 488×1055 (390 viewport), so the web images are lower resolution than the viewport. Windows images are full captures of the app window only (`PrintWindow`), so nothing else on screen is included.

## 2. Desktop IDE (19 designs) — Windows

None of the designs is reachable without signing in. Each row is **NOT CAPTURED**, not MISSING or PARTIAL: that judgement needs the screen on screen and was not made from code.

| # | Design screen | Status | Reason |
|---|---|---|---|
| 1 | Main window | NOT CAPTURED | behind sign-in |
| 2 | File explorer | NOT CAPTURED | behind sign-in |
| 3 | Search (greyed) | NOT CAPTURED | behind sign-in |
| 4 | Git with graph | NOT CAPTURED | behind sign-in |
| 5 | Test & Debug (greyed) | NOT CAPTURED | behind sign-in |
| 6 | Remote Explorer (greyed) | NOT CAPTURED | behind sign-in |
| 7 | Editor with file open | NOT CAPTURED | behind sign-in |
| 8 | Menus | NOT CAPTURED | behind sign-in |
| 9 | Bottom panels | NOT CAPTURED | behind sign-in |
| 10 | Agent conversation | NOT CAPTURED | behind sign-in |
| 11 | Agent history | NOT CAPTURED | behind sign-in |
| 12 | Agent popovers | NOT CAPTURED | behind sign-in |
| 13 | Status-bar popovers | NOT CAPTURED | behind sign-in |
| 14 | Title-bar popovers | NOT CAPTURED | behind sign-in |
| 15 | Settings | NOT CAPTURED | behind sign-in |
| 16 | Connectors (greyed) | NOT CAPTURED | behind sign-in |
| 17 | Remote Control, not connected | NOT CAPTURED | behind sign-in |
| 18 | Remote Control, connected | NOT CAPTURED | behind sign-in |
| 19 | Old Testing screen | skipped | not a target |

### What was reachable: the desktop sign-in (no design image exists for it)

Judged against the spec (`2026-12-04-aura-desktop-ide-redesign-design.md` section 4.1 and owner decision O2: the whole desktop app, sign-in included, is grey and blue). Colours are pixel samples from the capture, not read from code.

| Capture | Variant | Evidence | Status | Notes |
|---|---|---|---|---|
| `desktop-signin-dark-en-1600.png` | dark, English, 1600×900 | SEEN-WIN | PARTIAL | Title bar `#181818` = spec background. Card `#1E1E1E` = spec surface. Both buttons `#3170DC` = spec brand fill. The page background is a navy-to-grey gradient (`#21365B` left, `#1A1D24` right, `#1C273B` bottom), which is not a spec palette role. Product name "AURA AI IDE" is correct (O4) |
| `desktop-signin-dark-en-800-compact.png` | dark, English, 800×700 (compact, under 900) | SEEN-WIN | PARTIAL | The card is cut off at the bottom edge of the window: its lower border is not visible. Whether it scrolls was not tested |
| `desktop-signin-dark-en-1100-standard.png` | dark, English, 1100×720 (standard, under 1280) | SEEN-WIN | PARTIAL | Same palette as above |
| `desktop-signin-dark-en-1920-wide.png` | dark, English, 1920×1040 (wide) | SEEN-WIN | PARTIAL | Same palette; content centred with large empty margins |

Not captured for the desktop: **light theme** (the app follows the Windows theme and I did not change your Windows settings), **Arabic** (follows the Windows display language; not changed), **Linux**, and the largest-text-scale run.

## 3. Phone Engineer tab (6 designs) and phone Copilot, You and sign-in

All **NOT CAPTURED**: no physical Android phone was attached and the emulator attempt did not complete (section 7). No iOS device. Rows: code sessions, code session chat, file view, connected desktops, notifications, projects (the 6 designs), and Copilot empty state, You hub, phone sign-in (no design image) — each NOT CAPTURED.

## 4. Web app (live, signed out)

No design image exists for these screens. Judged against the 2026-11-17 refresh intent (indigo palette for Copilot and You). All English: the browser language could not be changed in this tool, so **Arabic and RTL were not seen on the web**.

Sixteen captures: 4 screens × {dark, light} × {1280, 390}. Files are `web-<screen>-<theme>-en-<width>.png` in `docs/reports/assets/client-ui-conformance-2026-12-06/`.

| Screen | dark 1280 | light 1280 | dark 390 | light 390 | Notes |
|---|---|---|---|---|---|
| Sign-in (choose method) | SEEN-WEB | SEEN-WEB | SEEN-WEB | SEEN-WEB | indigo palette, as intended |
| Sign-in, email form | SEEN-WEB | SEEN-WEB | SEEN-WEB | SEEN-WEB | |
| Create account | SEEN-WEB | SEEN-WEB | SEEN-WEB | SEEN-WEB | see observation 2 |
| Forgot password | SEEN-WEB | SEEN-WEB | SEEN-WEB | SEEN-WEB | see observation 2 |

Not captured on the web: Copilot, You and Engineer (all need a session), the 1280 page-beside-the-list layout for You and Engineer, and Arabic.

### JavaScript disabled (finding UI-009)

`web-shell-nojs-<theme>-en-<width>.png`, four captures (dark and light, 1280 and 390) in installed Chrome 157 with JavaScript off. Viewed directly: dark 1280. **Result: the visitor sees only the splash logo, the words "AURA AI" and an endless loading bar.** The page does contain `<noscript>AURA AI needs JavaScript to run.</noscript>`, and it is not visible. **UI-009 is CONFIRMED** in a real browser (the other three captures used the same procedure and were not individually inspected).

## 5. Targeted checks

Everything except the no-JS check needs a signed-in session or a phone, and was **not run**.

| Check | Result |
|---|---|
| Greyed items not focusable, tooltip "Not available yet" | NOT RUN (needs sign-in) |
| Pairing key format (`XXXX-XXXX-XXXX` vs `A7K-92X`, UI-001) | NOT RUN |
| Settings and sign-out reachable; approval before a command | NOT RUN |
| Arabic: clipping, LTR code areas, window buttons, letter joining | NOT RUN |
| OS text scale at the largest setting | NOT RUN |
| Snackbar, destructive button, empty-state Retry legibility (UI-004 to 006) | NOT RUN |
| Phone tap targets (UI-018) | NOT RUN |
| Push tap opens the joined IDE session (UI-003) | NOT TESTABLE: no paired phone, no push, no backend |
| JavaScript-off web shell (UI-009) | **CONFIRMED** (section 4) |

## 6. Screen-reader pass (A11Y-007)

**Not done.** No TalkBack (no phone) and no Narrator or NVDA session was run, and every flow named in A11Y-007 needs a signed-in session. Sign-in, Copilot send, Retry, approval, Engineer home, IDE open folder, F10 menus, Settings and editor tab are all **NOT RUN**. One related fact: on the web sign-in, the built-in browser's text and element search returned nothing (`get_page_text` empty, `find` no match), which suggests the Flutter web page exposes no text layer until accessibility is switched on. That is an observation about that tool, **not** a screen-reader result.

## 7. Not captured, and why

1. **No test backend or test account.** The app signs in through Firebase (Google or email). A local backend cannot accept a real Firebase or Google token; the backend's `mock_token` shortcut is test-mode only and the real client never sends it; and `scripts/run_desktop_stack.ps1` points at production. I did not sign in with anyone's real account or create one. Every screen after sign-in is therefore unseen.
2. **No Android phone.** `adb devices` was empty. The `Pixel_7` emulator was tried: with the default software GPU the guest did not boot in about 9 minutes; with the host GPU it booted in about 60 seconds. I stopped the app build onto it before it finished, because the emulator's disk image (5.5 GB) plus the first Gradle build took the C: drive from 12 GB to 3 GB free, on a machine where C: has previously been filled to 0.2 GB. Nothing was captured from it.
3. Light theme and Arabic on Windows: would need changing Windows settings.
4. Linux, iOS, macOS: no device.
5. Web Copilot, You and Engineer, and the 1280 master-detail layout: need a session.

## 8. Observations not in `04-gap-and-risk-register.md`

All low severity, all from the signed-out screens above. None is a confirmed defect against a design, because none of these screens has one.

1. **Desktop sign-in clips at a short window.** At 800×700 the card's bottom edge is cut off (SEEN-WIN). Related to UI-015 (no minimum window size).
2. **Web create-account and forgot-password keep the sign-in heading** "Welcome back" and the line "Sign in to sync your schedules, studies, workspace, and agents." above a Create-account or Send-reset-link form (SEEN-WEB, all variants).
3. **"Unlock with biometrics" is offered on a profile that has never signed in** (SEEN-WIN, fresh run). I did not press it; whether it can succeed was not tested.
4. **Desktop sign-in background is not a spec palette role** (`#21365B` to `#1A1D24` gradient), although the card, title bar and buttons are exact.
5. **Slow first paint on the web in the built-in browser:** the login appeared after roughly 6 to 18 seconds on the splash (not a controlled measurement; the pane may be throttled).

## 9. Findings in `04` confirmed or contradicted on a real device

| Finding | Result |
|---|---|
| UI-009 no-JS message hidden under the splash | **CONFIRMED** (Chrome 157, JavaScript off) |
| UI-001, 003, 004, 005, 006, 018, 019, 031 and all others | NOT TESTED here |

## 10. Counts

- MATCH **0**
- PARTIAL **1** screen (the desktop sign-in; four width captures)
- MISSING **0**
- DEVIATES **0**
- NOT CAPTURED **24 designed screens** (18 IDE targets + 6 phone), plus 3 phone screens without a design (Copilot, You, sign-in)
- Skipped by instruction: the Old Testing screen
- Web: 16 captures and 4 no-JS captures, with no design to score against

## 11. What is needed to finish WP-01

1. A **staging backend URL** (or a throwaway account on a deployment you control) so the Windows app can be pointed at it and **you sign in yourself** in the window. I can then capture the 18 IDE screens, the three shell widths, the menus and the targeted checks.
2. An **Android phone** (USB or Wi-Fi debugging) for the Engineer tab, Copilot, You, TalkBack and the push check. The emulator needs about 6 GB free on C: and is only emulator evidence.
3. Permission to change the Windows theme and display language during the run, or someone to do it, for light and Arabic.
