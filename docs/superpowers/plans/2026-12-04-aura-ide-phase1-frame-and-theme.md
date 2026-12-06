# AURA AI IDE, Phase 1: frame and theme. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Windows and Linux IDE takes the new design's colours, title bar, menus, rail, panels, status bar and Settings tab, with nothing that works today lost.

**Architecture:** Rebuild in place (spec approach A). State notifiers, daemon clients and the editor stay; widgets under `aura_client/lib/desktop/` change, plus a new palette pair in `core/design_system`. Menus and the command palette read one command list. Client only: no daemon or backend change.

**Tech Stack:** Flutter 3.44.6 (CI pin), Riverpod, go_router, `window_manager` (new), `google_fonts` (Inter), `flutter_test`.

**Spec:** `docs/superpowers/specs/2026-12-04-aura-desktop-ide-redesign-design.md` (phase 1 of section 9; sections 4.1, 4.2, 6).

## Global Constraints

- Colours are exactly the table in spec 4.1. No hex literals in widgets; read `AuraPalette.of(context)`.
- Everything inside the desktop app (account and sign-in screens too) uses the Engineer theme. Phone and web keep today's theme.
- Product name shown: "AURA AI IDE". Installer, update feed, package and binary identifiers do not change.
- A greyed control is visible, not actionable, announced as unavailable, with the tooltip "Not available yet". No control may look live and do nothing.
- Nothing that works today is removed without a new way to reach it.
- Greyed: Connectors, Test & Debug, Search, Remote Explorer, Extensions, Ports, Comments, Outline, Timeline, language-server commands. The Output tab stays live.
- Every new string goes in both `lib/l10n/app_en.arb` and `lib/l10n/app_ar.arb`, followed by `flutter gen-l10n`; generated files are committed. Code, terminal and diff areas stay left-to-right.
- `core/` and `desktop/` must still compile for web and mobile: anything importing `window_manager` or `dart:io` sits behind a conditional import with a stub.
- Existing layout rules (`desktop_breakpoint.dart`) stay.
- All commands below run from `aura_client/`. `flutter` is at `E:\Flutter\flutter\bin`.

## Before Task 1

- [ ] The Settings fix (`7a1d046b`, `d2a0a211`, branch `Anas/heuristic-carson-d59810`) is merged into `main`. **Stop if it is not**: Tasks 5 and 9 change its code.
- [ ] Create the work branch from that `main`.
- [ ] Run `flutter pub get`, `dart run build_runner build --delete-conflicting-outputs`, `flutter analyze`, `flutter test`, and write the baseline counts down for the PR. Report any failure that exists before your changes; do not fix it here.
- [ ] `git status`: if `flutter pub get` rewrote plugin registrant files with line endings only, restore them.

## Review Focus

1. An Edit-menu command acts on the text field that had focus before the menu opened, never silently on nothing. (Task 7)
2. Closing the window right after typing keeps the unsaved text. (Task 6)
3. A saved layout that remembers the old Control Center panel opens Source Control. (Task 3)
4. Agent tasks stay visible and usable with no folder open, a folder not shared, or a git error. (Task 3)
5. If window management fails to start, the app still starts with the system title bar and the menus are still there. (Tasks 6, 7)

## File Structure

| File (under `aura_client/`) | Responsibility |
|---|---|
| `lib/core/design_system/aura_palette.dart`, `aura_theme_v2.dart`, `typography.dart` | Engineer palette pair and theme |
| `lib/desktop/shell/unavailable.dart` (new) | The one greyed-control wrapper |
| `lib/desktop/control_center/agent_tasks_section.dart` (replaces `control_center_panel.dart`) | Agent tasks inside Source Control |
| `lib/desktop/workspace/open_folder.dart` (new) | "Open Folder" shared by the welcome page and the menu |
| `lib/desktop/settings/ide_settings_view.dart` (new) | Settings tab |
| `lib/desktop/window/window_chrome.dart`, `_io.dart`, `_stub.dart` (new) | Native window setup and controls |
| `lib/desktop/shell/menu/desktop_menus.dart`, `title_bar.dart` (new) | Menu model and title bar |
| `lib/desktop/shell/activity_bar.dart`, `status_bar.dart`, `bottom_panel.dart`, `desktop_shell.dart` | Restyled regions |

---

### Task 1: Save the design screens

**Files:**
- Create: `docs/design/aura-ide/*.jpg`, `docs/design/aura-ide/README.md` (repository root)

- [ ] **Step 1:** Copy the desktop screenshots named in `E:\AURA AI\.claude\worktrees\determined-ritchie-b927f2\docs\superpowers\specs\2026-12-04-aura-ide-designs-findings.md` ("Desktop screen" table) into `docs/design/aura-ide/`, named after the screen (`main-window.jpg`, `menus.jpg`, `settings-remote-control.jpg`, and so on). If the source folder is gone, open the design link in spec section 2 and capture each screen.
- [ ] **Step 2:** Write `README.md`: the design link, the capture date, and "colours are authoritative in the spec, not in these images".
- [ ] **Step 3:** Verify: `ls docs/design/aura-ide/*.jpg | wc -l` shows at least 18.
- [ ] **Step 4:** Commit: `git add docs/design/aura-ide; git commit -m "docs: save AURA AI IDE design screens"`

### Task 2: Engineer palette and theme

**Files:**
- Modify: `lib/core/design_system/aura_palette.dart`, `aura_theme_v2.dart`, `typography.dart`, `lib/main.dart`
- Test: `test/design_system_contrast_test.dart`, `test/desktop/engineer_theme_test.dart` (new)

**Interfaces:**
- Produces: `AuraPalette.panel` (`Color`, required; equals `surface` in the existing `light` and `dark`); `AuraPalette.engineerLight`, `AuraPalette.engineerDark`; `AuraThemeV2.engineerLight`, `AuraThemeV2.engineerDark` (`ThemeData`); `AuraTypography.textTheme(AuraPalette palette, {bool inter = false})`; `({ThemeData light, ThemeData dark, String title}) appThemes({required bool desktopIde})` in `main.dart`.

- [ ] **Step 1: Failing tests.** Add `'engineerLight'` and `'engineerDark'` to the palette map in the contrast test, and add `(textPrimary, panel)`, `(textSecondary, panel)`, `(textDisabled, panel)` to `aaTextPairs`. New file:

```dart
test('engineer palettes carry the spec colours', () {
  const d = AuraPalette.engineerDark, l = AuraPalette.engineerLight;
  expect([d.background, d.panel, d.surface, d.surfaceVariant],
      const [Color(0xFF181818), Color(0xFF1A1A1A), Color(0xFF1E1E1E), Color(0xFF242424)]);
  expect([l.background, l.panel, l.surface, l.surfaceVariant],
      const [Color(0xFFF3F3F3), Color(0xFFF8F8F8), Color(0xFFFFFFFF), Color(0xFFECECEC)]);
  expect(d.brand, const Color(0xFF3170DC));
  expect(l.brand, const Color(0xFF3170DC));
});
test('the desktop app uses the engineer theme and name; others do not', () {
  expect(appThemes(desktopIde: true).dark.extension<AuraPalette>()!.brand, const Color(0xFF3170DC));
  expect(appThemes(desktopIde: true).title, 'AURA AI IDE');
  expect(appThemes(desktopIde: false).dark.extension<AuraPalette>()!.brand, const Color(0xFF6366F1));
  expect(appThemes(desktopIde: false).title, 'AURA AI');
});
```

- [ ] **Step 2:** Run `flutter test test/desktop/engineer_theme_test.dart test/design_system_contrast_test.dart`. Expected: FAIL, `engineerDark` not defined.
- [ ] **Step 3: Implement.** Text, brand-text and status values come from spec 4.1 (`brandOnSurfaceText` is the "brand text and links" row; `onBrand` white). `border`: `0x14FFFFFF` dark, `0x1F000000` light. `brandGradient`: both stops `#3170DC`. `userBubbleGradient`: `#3170DC` to `#2A5FBA`. `glassGradient`: brand at the alphas the existing palettes use. Add `panel` to `copyWith` and `lerp`. `main.dart` passes `isDesktopIde` to `appThemes`.
- [ ] **Step 4:** Run the two files. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -am "feat(client): Engineer theme for the desktop IDE"` (add the new test file first).

### Task 3: Greyed-control wrapper, and Agent tasks inside Source Control

**Files:**
- Create: `lib/desktop/shell/unavailable.dart`, `lib/desktop/control_center/agent_tasks_section.dart`
- Delete: `lib/desktop/control_center/control_center_panel.dart` (move its dialogs and `_TaskCard` into the section unchanged)
- Modify: `lib/desktop/git/git_panel.dart`, `lib/desktop/state/desktop_application_state.dart`, `state_notifiers.dart`, `lib/desktop/shell/desktop_shell.dart`, `desktop_commands.dart`, `activity_bar.dart` (remove the AURA item), arb files
- Test: `test/desktop/agent_tasks_section_test.dart`, `test/desktop/unavailable_test.dart` (new), `test/desktop/layout_notifier_test.dart`, `test/ux/desktop_commands_test.dart`

**Interfaces:**
- Produces: `class AuraUnavailable extends StatelessWidget { const AuraUnavailable({super.key, required this.label, required this.child}); }` (tooltip `l10n.ideNotAvailableYet`; semantics `enabled: false` with `label`; child excluded from focus and pointer; tooltip still hoverable).
- Produces: `class AgentTasksSection extends ConsumerStatefulWidget` (collapsible, refresh button, task count in its header); `enum PrimarySidebarPanel { explorer, sourceControl }`.

- [ ] **Step 1: Failing tests.**

```dart
testWidgets('unavailable: tooltip, disabled semantics, child not tappable', ...);
// tap the wrapped button: its callback count stays 0; hovering shows 'Not available yet'.
test('a saved controlCenter panel opens Source Control', ...);
// insert a desktopLayoutState row with primarySidebarPanel 'controlCenter', publish WorkspaceOpened,
// expect state.primarySidebarPanel == PrimarySidebarPanel.sourceControl.
testWidgets('agent tasks show with no workspace open', ...);
testWidgets('agent tasks show when the folder is not shared', ...);
testWidgets('agent tasks show when git reports an error', ...);
// each: GitPanel with one seeded ControlCenterTask; expect the task's branch and its Merge button.
```

In `desktop_commands_test`, keep the id `view.controlCenter` and expect its title to be `Show Agent Tasks`.

- [ ] **Step 2:** Run those files. Expected: FAIL.
- [ ] **Step 3: Implement.** `GitPanel` becomes a `Column`: the existing body (its three early-return states included) in `Expanded`, then `AgentTasksSection`. Map the stored name `'controlCenter'` to `sourceControl` in `_loadLayout`. `showControlCenterPanel` callers use `showSourceControlPanel`. Strings: `ideNotAvailableYet` "Not available yet" / "غير متاح بعد"; `ideCmdShowAgentTasks` "Show Agent Tasks"; change `controlCenterTitle` to "Agent tasks". Keep `controlCenterEmpty` (a test pins its wording).
- [ ] **Step 4:** Run those files and `flutter test test/l10n`. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): agent tasks move into Source Control"` (stage the new and deleted files).

### Task 4: Open Folder as one function

**Files:**
- Create: `lib/desktop/workspace/open_folder.dart`
- Modify: `lib/desktop/workspace/workspace_welcome_page.dart:110`
- Test: `test/desktop/open_folder_test.dart` (new)

**Interfaces:**
- Produces: `Future<void> openFolderFlow(BuildContext context, WidgetRef ref, {Future<String?> Function()? pickDirectory})` (default `FilePicker.platform.getDirectoryPath`).

- [ ] **Step 1: Failing tests:** with `pickDirectory` returning a temporary folder, that workspace exists and is active afterwards; returning `null` changes nothing.
- [ ] **Step 2:** Run it. Expected: FAIL, function not defined.
- [ ] **Step 3:** Move the welcome page's `_openFolder` body into the function with the same behaviour; the page calls it.
- [ ] **Step 4:** Run it and `flutter test test/desktop`. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "refactor(client): share the open-folder flow"`

### Task 5: Settings tab with Account

**Files:**
- Create: `lib/desktop/settings/ide_settings_view.dart`
- Modify: `lib/desktop/state/desktop_application_state.dart`, `state_notifiers.dart`, `lib/desktop/shell/desktop_shell.dart`, `desktop_shortcuts.dart`, arb files
- Test: `test/desktop/ide_settings_view_test.dart` (new), `test/desktop/ide_settings_route_test.dart`

**Interfaces:**
- Produces: `LayoutState.showSettings` (bool, default false, **not persisted**); `LayoutNotifier.openSettings([IdeSettingsCategory category = IdeSettingsCategory.commonlyUsed])`, `closeSettings()`; `enum IdeSettingsCategory { commonlyUsed, textEditor, workbench, window, features, agent, remoteControl, account, extensions }`; `class IdeSettingsView extends ConsumerStatefulWidget`.

- [ ] **Step 1: Failing tests.** In the route test, the gear and "Open Settings" now open the tab with the IDE still mounted (no push to `/you`). New tests:

```dart
testWidgets('Account rows open their routes', ...);
// '/profile', '/appearance', '/plan', '/workspaces', '/sign-in-methods', '/two-step',
// '/server-environment', '/approvals', '/engineer-preferences', '/engineer-daemon', '/you'
testWidgets('categories with nothing real are unavailable', ...);
// textEditor, workbench, window, features, agent, extensions are AuraUnavailable
testWidgets('colour theme changes themeModeProvider', ...);
testWidgets('closing the settings tab returns to the open file unchanged', ...);
testWidgets('opening a file while settings is open shows the file', ...);
```

- [ ] **Step 2:** Run both files. Expected: FAIL.
- [ ] **Step 3: Implement.** The shell draws Settings over the editor area (header "Settings" with a close button), not as an editor tab, so file tabs, saving and hot exit are untouched; changing the active editor tab closes it. Live here: **Commonly Used** (Color Theme: system, light, dark), **Remote Control** (`HostdRemoteControlToggle(enabled: status.remoteControl)` from `hostdStatusProvider`, and a link to `/engineer-daemon`; pairing is phase 4), **Account**. Account row titles reuse the strings You uses for the same routes; the profile row's subtitle says sign-out is inside. The last row, "All account settings", goes to `/you`. `ShowSettingsRequested` opens the tab; add `Ctrl+,` and `Cmd+,`.
- [ ] **Step 4:** Run both files. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): Settings tab in the IDE"`

### Task 6: Window chrome

**Files:**
- Create: `lib/desktop/window/window_chrome.dart`, `window_chrome_io.dart`, `window_chrome_stub.dart`
- Modify: `pubspec.yaml` (`flutter pub add window_manager`; note the resolved version in the PR), `lib/main.dart`, `windows/runner/main.cpp:30`, `linux/runner/my_application.cc:48,52` (title "AURA AI IDE")
- Test: `test/desktop/window_chrome_test.dart` (new)

**Interfaces:**
- Produces:

```dart
abstract class WindowChrome {
  bool get isCustom; // false: the system title bar stays
  Future<void> minimize();
  Future<void> toggleMaximize();
  Future<void> close(Future<void> Function() beforeClose);
  Widget dragArea({required Widget child});
}
Future<WindowChrome> initWindowChrome(); // never throws
final windowChromeProvider = Provider<WindowChrome>(...); // overridden in main()
```

- [ ] **Step 1: Failing tests** (the plugin calls sit behind a small interface so a fake can throw or record):

```dart
test('a failing window plugin yields the system title bar', ...); // isCustom == false, no throw
test('close runs beforeClose to completion before closing', ...); // recorded: ['flush', 'close']
test('close still closes when beforeClose throws or takes over 2 s', ...);
```

- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3: Implement.** `_io` uses `windowManager` with a hidden title bar, only when `isDesktopIde`; any error returns the stub (`isCustom == false`). `beforeClose` is `EditorNotifier.flushBackups`, limited to 2 s. The operating system's close button runs the same path (`setPreventClose(true)` plus a window listener).
- [ ] **Step 4:** Run it. Then `flutter build windows --debug` and `flutter build web` both succeed.
- [ ] **Step 5:** `grep -rn "AURA AI\"" windows ../deploy ../scripts ../.github` for code that finds the window by its old title; change only visible titles.
- [ ] **Step 6:** Commit: `git commit -m "feat(client): custom window chrome with a safe fallback"`

### Task 7: Menus and title bar

**Files:**
- Create: `lib/desktop/shell/menu/desktop_menus.dart`, `lib/desktop/shell/title_bar.dart`
- Modify: `lib/desktop/shell/desktop_commands.dart`, `desktop_shortcuts.dart`, `desktop_shell.dart`, `bottom_panel.dart`, `lib/desktop/events/ide_event.dart`, arb files
- Test: `test/desktop/title_bar_test.dart`, `test/ux/desktop_menus_test.dart` (new)

**Interfaces:**
- Consumes: `buildDesktopCommands`, `windowChromeProvider`, `openFolderFlow`, `AuraUnavailable`, `LayoutNotifier.openSettings`.
- Produces:

```dart
sealed class DesktopMenuEntry {}
class MenuCommand extends DesktopMenuEntry { final String commandId; }
class MenuSeparator extends DesktopMenuEntry {}
class MenuUnavailable extends DesktopMenuEntry { final String label; final String? shortcut; }
class DesktopMenu { final String title; final List<DesktopMenuEntry> entries; }
List<DesktopMenu> buildDesktopMenus(AppLocalizations l10n, {required String mod});
class ShowBottomTabRequested extends IdeEvent { final BottomTab tab; } // enum BottomTab { terminal, problems, debugConsole, output }
```

Menus follow the design (`docs/design/aura-ide/menus.jpg`): File, Edit, Selection, View, Go, Run, Terminal, Help. These entries are **live** (a `MenuCommand`); every other drawn entry is `MenuUnavailable`:

| Menu | Live entries and command ids |
|---|---|
| File | Open Folder `file.openFolder` (new), Save `file.save`, Close Editor `file.closeTab`, Preferences `view.settings`, Exit `app.exit` (new) |
| Edit | `edit.undo`, `edit.redo`, `edit.cut`, `edit.copy`, `edit.paste` (all new) |
| Selection | Select All `edit.selectAll` (new) |
| View | `view.commandPalette` (new), `view.explorer`, `view.sourceControl`, `view.controlCenter`, `aura.toggleAgentPanel`, `view.problems`, `view.output`, `view.debugConsole` (new), `view.focusTerminal`, `view.toggleSidebar`, `view.togglePanel` |
| Go | `file.goToFile` |
| Terminal | `view.focusTerminal` (New and Split Terminal are phase 3) |
| Help | `view.commandPalette` |

Run's entries stay unavailable here; the Debug Console keeps its own start controls.

- [ ] **Step 1: Failing tests.**

```dart
test('every MenuCommand id exists in buildDesktopCommands', ...);
testWidgets('Edit > Select All then Copy act on the focused field', ...);
// focus a TextField holding 'abc', choose Select All, then Copy; clipboard holds 'abc'.
testWidgets('Edit commands are disabled when no text field had focus', ...);
testWidgets('menus open and activate with the keyboard only', ...);
testWidgets('at compact width the menus collapse into one button without overflow', ...);
testWidgets('with the system title bar the menus show and the window buttons do not', ...);
testWidgets('the chat toggle opens and closes the chat panel; Ctrl+L opens it', ...);
testWidgets('View > Output shows the panel on the Output tab', ...);
```

- [ ] **Step 2:** Run both files. Expected: FAIL.
- [ ] **Step 3: Implement.** `MenuBar`, `SubmenuButton`, `MenuItemButton`. Capture `FocusManager.instance.primaryFocus?.context` when a menu opens and run edit commands with `Actions.maybeInvoke` on it (`UndoTextIntent`, `RedoTextIntent`, `CopySelectionTextIntent`, `PasteTextIntent`, `SelectAllTextIntent`). A command with a null `onInvoke` shows disabled with its `disabledReason`. Title bar, in order: logo, menus, centred "<file> — <folder> — AURA AI IDE" (absent parts omitted), command search, toggles for primary sidebar, panel and chat, then window buttons only when `isCustom`; the middle is `dragArea`. Window buttons stay on the physical right in Arabic. Add `Ctrl+L` / `Cmd+L` to open chat; keep `Ctrl+J`. `BottomPanel` handles `ShowBottomTabRequested` as it handles `FocusTerminalRequested`.
- [ ] **Step 4:** Run both files and `flutter test test/ux/command_palette_test.dart test/ux/desktop_commands_test.dart`. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): IDE title bar and menus"`

### Task 8: Status bar

**Files:**
- Modify: `lib/desktop/shell/status_bar.dart`, arb files
- Test: `test/desktop/status_bar_test.dart` (new)

**Interfaces:**
- Consumes: `openSettings(IdeSettingsCategory.account)`, `showExplorerPanel`, `showSourceControlPanel`, `ShowBottomTabRequested(BottomTab.problems)`.

- [ ] **Step 1: Failing tests:** the remote button opens the Explorer (where the computer panel is); the branch opens Source Control; error and warning counts match `diagnosticsNotifierProvider` and open Problems; "AURA" opens Settings at Account; the bell lists an available update and otherwise says "No new notifications"; the repair item and the pending-approvals dialog behave as before.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3: Implement** in the design's order. Left: remote button, branch, errors and warnings. Right: Ln/Col, tab settings (`AuraUnavailable`), encoding, line ending, language of the active file, pending approvals, update item, AURA, bell. Today's host connection text becomes the remote button's label and tooltip. Background `palette.background`.
- [ ] **Step 4:** Run it with `test/desktop/repair_flow_test.dart` and `desktop_shell_smoke_test.dart`. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): restyle the IDE status bar"`

### Task 9: Rail, panels, Explorer and empty editor

**Files:**
- Modify: `lib/desktop/shell/activity_bar.dart`, `bottom_panel.dart`, `desktop_shell.dart`, `lib/desktop/explorer/explorer_panel.dart`, arb files
- Create: `lib/desktop/editor/editor_empty_state.dart`
- Test: `test/ux/activity_bar_test.dart`, `test/desktop/bottom_panel_test.dart` (new), `test/desktop/desktop_shell_smoke_test.dart`

**Interfaces:**
- Consumes: `AuraUnavailable`, `AgentTasksSection`'s notifier, the title bar toggles and `file.goToFile` / `view.togglePanel` (which replace the rail items removed here).

- [ ] **Step 1: Failing tests.** Rail, in order: Explorer, Source Control (live); Connectors, Test & Debug, Search, Remote Explorer, Extensions (`AuraUnavailable`); Settings at the foot. The Source Control badge equals changed files plus agent tasks and is absent at zero. Replace the Go to File and Panel tooltip expectations with checks that `file.goToFile` and `view.togglePanel` still work. Bottom panel: Terminal, Problems, Debug Console, Output live in that order; Ports and Comments unavailable; a close button hides the panel. Shell: with a folder open and no tab, the empty state shows "AURA AI IDE" and "Code with Agent Ctrl+L"; with no folder, the welcome page still shows.
- [ ] **Step 2:** Run the three files. Expected: FAIL.
- [ ] **Step 3: Implement.** Remove the Go to File, Panel and Agents rail items. Keep `BottomPanel`'s `TabController` length at 4; the two unavailable tabs are drawn beside the tab bar. Explorer gains greyed "Outline" and "Timeline" headers above `HostPanel`. The shell asks for one git refresh (only when the folder is shared) and one agent-task refresh when a workspace opens, so the badge is right before the panel is opened. Colours: rail and sidebar `background`, editor `surface`, bottom and chat panels `panel`.
- [ ] **Step 4:** Run the three files. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): new rail, panels and empty editor"`

### Task 10: Whole-phase check

- [ ] **Step 1:** `flutter analyze` (no issues) and `flutter test` (all pass; quote counts against the baseline).
- [ ] **Step 2:** `flutter test test/ux/rtl_layout_test.dart test/ux/hardcoded_text_ratchet_test.dart test/l10n test/ux/icon_button_tooltip_test.dart`. Expected: PASS.
- [ ] **Step 3:** `flutter build windows --release` and `flutter build web` succeed. Run `flutter build linux` on Linux; if no Linux machine is available, say so.
- [ ] **Step 4:** Run the app on Windows. Capture main window, menus, Source Control, Settings and bottom panels in dark and light, English and Arabic, wide and compact, beside the saved design screens. State that Linux was not looked at if it was not.
- [ ] **Step 5:** By hand: type in a file and close the window at once with each close button; reopen and confirm the text is there. Drag, maximise, restore and snap the window.
- [ ] **Step 6:** Add one line under "Shared brand" in `docs/superpowers/specs/2026-11-17-client-design-refresh-design.md` pointing to section 8 of the new spec.
- [ ] **Step 7:** Update `docs/status/` for the desktop app with what was verified and what was not. Commit.

## Not in this phase

Chat panel contents (phase 2; it only takes the new colours here). Git graph, breadcrumbs, the Explorer and editor tab
context menus as drawn (today's menus stay), branch and layout popovers, multiple terminals (phase 3). The Remote Control pairing screen (phase 4). Anything in `aura_hostd` or `aura_backend`.
