/// End-to-end journeys of the Desktop IDE on Windows: the real app in a real window, a real
/// `aura_hostd`, real files and a real git repository. See `scripts/e2e_desktop_ide.ps1`.
///
/// Not covered: sign-in, the AI chat (no backend), the OS folder dialog, real OS keyboard and
/// mouse input (events are injected into the framework), and the window's own buttons.
library;

import 'dart:io';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/editor/quick_open_dialog.dart';
import 'package:aura_client/desktop/git/git_panel.dart';
import 'package:aura_client/desktop/window/window_chrome.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:xterm/xterm.dart' as xterm;

import 'support/e2e_env.dart';
import 'support/ide_robot.dart';

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  binding.framePolicy = LiveTestWidgetsFlutterBindingFramePolicy.fullyLive;

  final hostd = Hostd();
  final backend = FakeBackend();
  late WindowChrome windowChrome;
  var testNumber = 0;

  setUpAll(() async {
    requireSandbox();
    windowChrome = await initE2eWindowChrome();
    await backend.start();
    await hostd.start();
  });

  tearDownAll(() async {
    await hostd.stop();
    await backend.stop();
  });

  /// A fresh profile, workspace and daemon grant list for every journey, and a screenshot of
  /// the screen it ended on.
  void journey(String name, Future<void> Function(IdeRobot ide, Workspace workspace) body) {
    testWidgets(name, (tester) async {
      final slug = '${(++testNumber).toString().padLeft(2, '0')}_${name.replaceAll(RegExp('[^a-zA-Z0-9]+'), '_')}';
      final dir = p.join(sandboxRoot, 'tests', slug);
      FlutterSecureStorage.setMockInitialValues({});
      SharedPreferences.setMockInitialValues({});
      await hostd.revokeAll();
      final workspace = await Workspace.create(dir);
      final ide = IdeRobot(tester, profileDir: p.join(dir, 'profile'), windowChrome: windowChrome);
      final report = FlutterError.onError;
      FlutterError.onError = (details) {
        final message = details.exceptionAsString();
        if (message.contains('overflowed by')) {
          ide.overflows.add(message.split('\n').first);
          debugPrint('layout overflow in "$name": ${ide.overflows.last}');
        } else {
          report?.call(details);
        }
      };
      var passed = false;
      try {
        await ide.launch();
        await body(ide, workspace);
        passed = true;
      } finally {
        await ide.screenshot(passed ? slug : 'FAIL_$slug');
        await ide.shutDown();
        FlutterError.onError = report;
      }
    });
  }

  // First on purpose: the app fetches its font on a fresh profile, and once one journey has had
  // it the rest find it already loaded. The menu is drawn in the fallback font first, then
  // again when the real one arrives.
  journey('menu labels stay on one line after the fonts arrive', (ide, workspace) async {
    final menus = [
      ide.l10n.ideMenuFile,
      ide.l10n.ideMenuEdit,
      ide.l10n.ideMenuSelection,
      ide.l10n.ideMenuView,
      ide.l10n.ideMenuGo,
      ide.l10n.ideMenuRun,
      ide.l10n.ideMenuTerminal,
      ide.l10n.ideMenuHelp,
    ];
    await ide.waitFor(find.text(menus.first));
    final support = Directory(p.join(ide.profileDir, 'support'));
    bool fontsFetched() =>
        support.existsSync() && support.listSync().any((entry) => entry.path.endsWith('.ttf'));
    // Offline, no font ever arrives and there is nothing to check.
    await ide.waitUntil('the fonts to be downloaded', fontsFetched, timeout: const Duration(seconds: 40));
    await ide.pumpFor(const Duration(seconds: 3));
    await ide.screenshot('menus_after_fonts');

    for (final label in menus) {
      final height = ide.tester.getSize(find.text(label)).height;
      expect(height, lessThan(24), reason: '"$label" is ${height.round()} px tall: it has wrapped');
    }
  });

  journey('starts on the welcome page', (ide, workspace) async {
    await ide.waitFor(find.text(ide.l10n.appNameIde));
    expect(find.text(ide.l10n.workspaceOpenFolder), findsOneWidget);
    expect(find.text(ide.l10n.workspaceNoRecent), findsOneWidget);
  });

  journey('Open Folder grants the folder and lists its files', (ide, workspace) async {
    await ide.openFolder(workspace.path);

    await ide.waitFor(ide.inExplorer('README.md'), what: 'README.md in the Explorer');
    expect(ide.inExplorer('src'), findsOneWidget);
    final granted = await hostd.grantedRoots();
    expect(granted.where((root) => p.equals(root, workspace.path)), hasLength(1));
  });

  journey('declining the grant keeps the files closed until access is given', (ide, workspace) async {
    await ide.openFolder(workspace.path, grant: false);

    await ide.waitFor(find.text(ide.l10n.explorerAccessRequiredTitle));
    expect(ide.inExplorer('README.md'), findsNothing);
    expect(await hostd.grantedRoots(), isEmpty);

    await ide.tap(find.text(ide.l10n.explorerGrantAccess));
    await ide.tap(find.text(ide.l10n.explorerGrant));
    await ide.waitFor(ide.inExplorer('README.md'), what: 'README.md after granting');
    expect(await hostd.grantedRoots(), hasLength(1));
  });

  journey('editing a file and pressing Ctrl+S writes it', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.openFromExplorer('README.md');
    expect(ide.editorText, '# e2e project\n');

    await ide.typeInEditor('# e2e project\nsaved by e2e\n');
    expect(ide.activeTabIsDirty, isTrue);
    expect(workspace.read('README.md'), '# e2e project\n', reason: 'nothing is written before saving');

    await ide.ctrl(LogicalKeyboardKey.keyS);
    await ide.waitUntil('the tab to be clean', () => !ide.activeTabIsDirty);
    expect(workspace.read('README.md'), '# e2e project\nsaved by e2e\n');
  });

  journey('a file changed on disk is not overwritten without asking', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.openFromExplorer('README.md');
    await ide.typeInEditor('mine\n');
    workspace.write('README.md', 'theirs\n');

    await ide.ctrl(LogicalKeyboardKey.keyS);
    await ide.waitFor(find.text(ide.l10n.editorDiskChangedTitle));
    await ide.tap(find.text(ide.l10n.cancel));
    expect(workspace.read('README.md'), 'theirs\n');
    expect(ide.activeTabIsDirty, isTrue);

    await ide.ctrl(LogicalKeyboardKey.keyS);
    await ide.tap(find.text(ide.l10n.editorOverwrite));
    await ide.waitUntil('the overwrite', () => workspace.read('README.md') == 'mine\n');
  });

  journey('keyboard shortcuts work right after opening a folder', (ide, workspace) async {
    await ide.waitFor(find.text(ide.l10n.workspaceOpenFolder));
    debugPrint('on the welcome page: ${ide.describeFocus()}');
    await ide.openFolder(workspace.path);
    await ide.waitFor(ide.inExplorer('README.md'));
    debugPrint('before Ctrl+P: ${ide.describeFocus()}');

    await ide.ctrl(LogicalKeyboardKey.keyP);
    await ide.waitFor(
      find.byType(QuickOpenDialog),
      what: 'Quick Open after Ctrl+P (${ide.describeFocus()})',
      timeout: const Duration(seconds: 5),
    );
  });

  journey('Quick Open finds and opens a nested file', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.openFromExplorer('README.md');
    await ide.clickIntoEditor();

    await ide.ctrl(LogicalKeyboardKey.keyP);
    await ide.waitFor(find.byType(QuickOpenDialog));
    final dialog = find.byType(QuickOpenDialog);
    await ide.tester.enterText(find.descendant(of: dialog, matching: find.byType(EditableText)), 'helper');
    await ide.tap(find.descendant(of: dialog, matching: find.textContaining('helper.txt', findRichText: true)));

    await ide.waitFor(ide.tabTitled('helper.txt'));
    await ide.waitUntil(
      'the file text',
      () => ide.editorField.evaluate().isNotEmpty && ide.editorText == 'nested file\n',
    );
  });

  journey('unsaved text survives the app being killed', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.openFromExplorer('README.md');
    await ide.typeInEditor('typed but never saved\n');
    await ide.pumpFor(const Duration(seconds: 3)); // past the one-second backup delay

    await ide.shutDown();
    await ide.launch();

    // The app starts on the welcome page; the folder is opened again from Recent.
    await ide.tap(find.text('project'));
    await ide.waitFor(ide.tabTitled('README.md'), what: 'the restored tab');
    await ide.waitUntil(
      'the restored text',
      () => ide.editorField.evaluate().isNotEmpty && ide.editorText == 'typed but never saved\n',
    );
    expect(ide.activeTabIsDirty, isTrue);
    expect(workspace.read('README.md'), '# e2e project\n');
  });

  /// Opens Source Control, stages everything and types [message].
  Future<void> stageAndType(IdeRobot ide, Workspace workspace, String message) async {
    workspace.write('README.md', '# changed\n');
    await ide.openFolder(workspace.path);

    await ide.tap(find.byTooltip(ide.l10n.ideActivitySourceControl));
    await ide.tap(find.descendant(of: find.byType(GitPanel), matching: find.text(ide.l10n.gitStageAll)));
    await ide.waitFor(find.text(ide.l10n.gitUnstageAll), what: 'the change to be staged');

    await ide.tester.enterText(
      find.descendant(
        of: find.widgetWithText(AuraTextField, ide.l10n.gitCommitMessageHint),
        matching: find.byType(EditableText),
      ),
      message,
    );
  }

  bool commitEnabled(IdeRobot ide) =>
      ide.tester.widget<AuraButton>(find.widgetWithText(AuraButton, ide.l10n.gitCommit)).onPressed != null;

  journey('Commit is enabled as soon as a message is typed', (ide, workspace) async {
    await stageAndType(ide, workspace, 'a message');
    await ide.tester.pump(const Duration(milliseconds: 50));

    expect(commitEnabled(ide), isTrue, reason: 'the message is typed and a change is staged');
  });

  journey('Source Control stages and commits a change', (ide, workspace) async {
    await stageAndType(ide, workspace, 'commit made by e2e');
    await ide.waitUntil('the Commit button to enable', () => commitEnabled(ide));
    await ide.tap(find.widgetWithText(AuraButton, ide.l10n.gitCommit));
    await ide.waitFor(find.text(ide.l10n.gitNoChanges), what: 'a clean tree');

    expect(await workspace.git(['log', '-1', '--format=%s']), 'commit made by e2e');
    expect(await workspace.git(['status', '--porcelain']), isEmpty);
  });

  journey('Source Control fits its sidebar at the default window size', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.tap(find.byTooltip(ide.l10n.ideActivitySourceControl));
    await ide.waitFor(find.text(ide.l10n.gitNoChanges));
    await ide.pumpFor(const Duration(seconds: 1));

    expect(ide.overflows, isEmpty);
  });

  journey('an agent write waits for approval in the IDE', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.waitUntil('the daemon to reach the backend', () => backend.agentConnected);
    final task = await backend.call('create_task', {'cwd': workspace.path});
    final taskId = (task['result'] as Map<String, dynamic>)['task_id'] as String;
    final approvals = find.byTooltip(ide.l10n.ideStatusPendingApprovals(1));

    for (final approve in [false, true]) {
      final name = approve ? 'approved.txt' : 'rejected.txt';
      final reply = backend.call('write_file', {
        'task_id': taskId,
        'path': workspace.file(name).path,
        'content': 'written by the agent\n',
      });
      await ide.tap(approvals);
      await ide.waitFor(find.text(ide.l10n.idePendingApprovalsTitle));
      expect(workspace.file(name).existsSync(), isFalse, reason: 'nothing is written while waiting');
      if (approve) await ide.screenshot('approval_prompt');
      await ide.tap(find.text(approve ? ide.l10n.ideApprove : ide.l10n.pendingActionsReject));

      final frame = await reply;
      expect(frame['type'], approve ? 'result' : 'error', reason: '$frame');
      expect(workspace.file(name).existsSync(), approve);
      await ide.waitGone(find.text(ide.l10n.idePendingApprovalsTitle), what: 'the approvals dialog to close');
      await ide.waitGone(approvals);
    }
  });

  journey('the terminal needs a trusted folder, then runs a command', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.tap(find.byTooltip(ide.l10n.ideCmdShowPanel));
    await ide.waitFor(find.text(ide.l10n.terminalUntrusted));
    await ide.screenshot('terminal_untrusted');

    await ide.tap(find.byTooltip(ide.l10n.ideActivitySettings));
    await ide.tap(find.byKey(const Key('ide-settings-category-remoteControl')));
    await ide.tap(find.text(ide.l10n.engineeringDaemonTitle));
    final root = (await hostd.grantedRoots()).single;
    await ide.tap(find.descendant(of: find.widgetWithText(ListTile, root), matching: find.byType(Switch)));
    await ide.waitFor(find.text(ide.l10n.engineeringRootTrusted));
    // The daemon screen has no back button; the app rail beside it returns to the IDE.
    await ide.tap(find.text(ide.l10n.settingsDesktopIdeTitle));
    await ide.pumpFor(const Duration(seconds: 1));

    final view = find.byType(xterm.TerminalView);
    await ide.waitFor(view, what: 'a terminal session', timeout: const Duration(seconds: 30));
    await ide.pumpFor(const Duration(seconds: 2)); // the shell's own startup
    final terminal = ide.tester.widget<xterm.TerminalView>(view).terminal;
    // PowerShell takes `word> file` as two arguments; the space makes it a redirection.
    terminal.textInput('echo aura-e2e-terminal > terminal.txt');
    terminal.keyInput(xterm.TerminalKey.enter);

    final marker = workspace.file('terminal.txt');
    // Windows PowerShell writes redirected output as UTF-16, so the NULs are dropped.
    String markerText() => String.fromCharCodes(marker.readAsBytesSync().where((byte) => byte != 0));
    await ide.waitUntil(
      'the command to write terminal.txt',
      () => marker.existsSync() && markerText().contains('aura-e2e-terminal'),
    );
  });

  journey('a dead daemon is reported, and the IDE recovers when it returns', (ide, workspace) async {
    await ide.openFolder(workspace.path);
    await ide.waitFor(ide.inExplorer('README.md'));

    await hostd.kill();
    try {
      await ide.waitFor(find.text(ide.l10n.explorerHostOffline), what: 'the offline badge');
      await ide.screenshot('daemon_offline');
    } finally {
      await hostd.start();
    }

    await ide.waitGone(find.text(ide.l10n.explorerHostOffline), what: 'the offline badge to clear');
    await ide.tap(find.byTooltip(ide.l10n.ideActivitySourceControl));
    await ide.waitFor(find.text(ide.l10n.gitNoChanges), what: 'Source Control to work again');
  });

  // The daemon must not have been given anything outside the sandbox by any journey above.
  test('no journey granted a folder outside the sandbox', () async {
    for (final root in await hostd.grantedRoots()) {
      expect(p.isWithin(Directory(sandboxRoot).resolveSymbolicLinksSync(), root), isTrue, reason: root);
    }
  });
}
