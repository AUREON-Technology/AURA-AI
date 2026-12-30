/// Coverage journeys the main end-to-end suite does not have: every desktop screen at two window
/// sizes, every command in the command palette's list, and every IDE Settings category.
///
/// Run it the same way: `scripts/e2e_desktop_ide.ps1 -TestFile desktop_ide_coverage_test.dart`.
/// The backend is the fake one, so every HTTP request is answered 404: these journeys check that
/// screens open and survive that, not what they show with real data.
library;

import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/desktop/settings/ide_settings_view.dart';
import 'package:aura_client/features/engineering/presentation/agent_activity_center_page.dart';
import 'package:aura_client/features/settings/presentation/settings_groups.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import 'support/e2e_env.dart';
import 'support/ide_robot.dart';

final _screens = <String>[
  '/settings',
  for (final group in SettingsGroup.values) '/settings/${group.name}',
  '/profile',
  '/appearance',
  '/server-environment',
  '/tools',
  '/engineer-preferences',
  '/engineer-daemon',
  '/workspaces/e2e',
  '/plan',
  '/sign-in-methods',
  '/two-step',
  '/invite',
  '/team-chats',
  '/approvals',
  '/permissions',
  '/engineer-tasks',
  '/engineer-tasks/new',
  '/engineer-tasks/describe',
  '/engineer-tasks/e2e-missing',
  kAgentActivityPath,
  '/github-connect',
];

/// Screens of the mobile and web app, which the desktop build sends to the IDE.
const _notOnDesktop = [
  '/chat', '/planner', '/library', '/knowledge', '/memory', '/tasks', '/goals', '/projects',
  '/automations', '/skills', '/custom-agents', '/analytics', '/models', '/usage', '/feedback',
];

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  binding.framePolicy = LiveTestWidgetsFlutterBindingFramePolicy.fullyLive;

  final hostd = Hostd();
  final backend = FakeBackend();
  late final windowChrome = initE2eWindowChrome();
  var testNumber = 0;

  setUpAll(() async {
    requireSandbox();
    await backend.start();
    await hostd.start();
  });

  tearDownAll(() async {
    await hostd.stop();
    await backend.stop();
  });

  /// Like the main suite's `journey`, but every framework error is collected and reported per
  /// case, so one broken screen does not hide the ones after it.
  void journey(String name, Future<void> Function(IdeRobot ide, Workspace workspace, List<String> errors) body) {
    testWidgets(name, (tester) async {
      final slug = 'cov${(++testNumber).toString().padLeft(2, '0')}_${name.replaceAll(RegExp('[^a-zA-Z0-9]+'), '_')}';
      final dir = p.join(sandboxRoot, 'tests', slug);
      FlutterSecureStorage.setMockInitialValues({});
      SharedPreferences.setMockInitialValues({});
      await hostd.revokeAll();
      final workspace = await Workspace.create(dir);
      final ide = IdeRobot(tester, profileDir: p.join(dir, 'profile'), windowChrome: await windowChrome);
      final errors = <String>[];
      final report = FlutterError.onError;
      FlutterError.onError = (details) => errors.add(details.exceptionAsString().split('\n').first);
      var passed = false;
      try {
        await ide.launch();
        await body(ide, workspace, errors);
        passed = true;
      } finally {
        await ide.screenshot(passed ? slug : 'FAIL_$slug');
        await ide.shutDown();
        FlutterError.onError = report;
      }
    });
  }

  for (final size in const [Size(1280, 800), Size(800, 600)]) {
    final label = '${size.width.round()}x${size.height.round()}';
    journey('every desktop screen opens at $label', (ide, workspace, errors) async {
      ide.tester.view.physicalSize = size;
      ide.tester.view.devicePixelRatio = 1;
      addTearDown(ide.tester.view.reset);
      final router = ide.container.read(routerProvider);
      final problems = <String>[];
      for (final screen in _screens) {
        errors.clear();
        router.go(screen);
        await ide.pumpFor(const Duration(seconds: 3));
        final landed = router.routerDelegate.currentConfiguration.uri.path;
        final blank = find.byType(Text).evaluate().isEmpty;
        final spinning = find.byType(CircularProgressIndicator).evaluate().isNotEmpty;
        await ide.screenshot('screen_${label}_${screen.replaceAll('/', '_')}');
        final found = [
          if (landed != screen) 'landed on $landed',
          if (blank) 'no text drawn',
          if (spinning) 'still loading after 3s',
          ...errors.toSet(),
        ];
        debugPrint('SCREEN $label $screen: ${found.isEmpty ? 'ok' : found.join(' | ')}');
        if (found.isNotEmpty) problems.add('$screen: ${found.join(' | ')}');
      }
      expect(problems, isEmpty, reason: problems.join('\n'));
    });
  }

  journey('mobile and web screens are not reachable on desktop', (ide, workspace, errors) async {
    final router = ide.container.read(routerProvider);
    final problems = <String>[];
    for (final screen in _notOnDesktop) {
      router.go(screen);
      await ide.pumpFor(const Duration(seconds: 1));
      final landed = router.routerDelegate.currentConfiguration.uri.path;
      debugPrint('REDIRECT $screen -> $landed');
      if (!landed.startsWith('/ide')) problems.add('$screen stayed on $landed');
    }
    expect(problems, isEmpty);
  });

  journey('every IDE Settings category opens', (ide, workspace, errors) async {
    await ide.ctrl(LogicalKeyboardKey.comma);
    await ide.waitFor(find.byType(IdeSettingsView));
    for (final category in ['commonlyUsed', 'remoteControl', 'account', 'updates']) {
      errors.clear();
      await ide.tap(find.byKey(Key('ide-settings-category-$category')));
      await ide.pumpFor(const Duration(seconds: 2));
      await ide.screenshot('settings_$category');
      debugPrint('SETTINGS $category: ${errors.isEmpty ? 'ok' : errors.toSet().join(' | ')}');
      expect(errors, isEmpty, reason: category);
    }
    await ide.ctrl(LogicalKeyboardKey.keyW);
    await ide.waitGone(find.byType(IdeSettingsView), what: 'Ctrl+W to close Settings');
  });

  /// Runs each command through the palette, as a person would, and notes the ones that are
  /// disabled, missing, or raise an error.
  journey('every command in the palette runs', (ide, workspace, errors) async {
    await ide.openFolder(workspace.path);
    await ide.openFromExplorer('README.md');
    final l = ide.l10n;
    final commands = <String>[
      l.ideCmdGoToFile,
      l.ideMenuSelectAll,
      l.ideMenuToggleLineComment,
      l.ideMenuUndo,
      l.ideMenuRedo,
      l.ideMenuFind,
      l.ideCmdShowExplorer,
      l.ideCmdShowSourceControl,
      l.ideCmdShowAgentPanel,
      l.ideCmdShowApprovals,
      l.ideCmdShowTasks,
      l.ideCmdShowAgentTasks,
      l.ideCmdHideSidebar,
      l.ideCmdShowSidebar,
      l.ideCmdShowPanel,
      l.ideCmdFocusTerminal,
      l.ideCmdShowProblems,
      l.ideCmdShowOutput,
      l.ideCmdShowDebugConsole,
      l.ideCmdOpenSettings,
      l.ideCmdCloseEditor,
      l.shortcutsTitle,
      l.ideCmdShowAgent,
      l.ideCmdHideAgent,
      l.ideCmdRefreshSourceControl,
    ];
    final problems = <String>[];
    for (final title in commands) {
      errors.clear();
      await ide.tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await ide.tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await ide.tester.sendKeyEvent(LogicalKeyboardKey.keyP);
      await ide.tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await ide.tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await ide.pumpFor(const Duration(milliseconds: 600));
      final field = find.descendant(of: find.byType(Dialog), matching: find.byType(TextField));
      String? problem;
      if (field.evaluate().isEmpty) {
        problem = 'palette did not open';
      } else {
        await ide.tester.enterText(field.first, title);
        await ide.pumpFor(const Duration(milliseconds: 300));
        final row = find.descendant(of: find.byType(Dialog), matching: find.text(title, findRichText: true));
        // The field itself holds the same text, so a listed command is a second match.
        if (row.evaluate().length < 2) {
          problem = 'not listed';
        } else {
          await ide.tester.tap(row.last);
          await ide.pumpFor(const Duration(seconds: 1));
        }
      }
      // Close whatever the command opened (quick open, shortcut list, or the palette itself).
      if (find.byType(Dialog).evaluate().isNotEmpty) {
        await ide.tester.sendKeyEvent(LogicalKeyboardKey.escape);
        await ide.pumpFor(const Duration(milliseconds: 600));
      }
      if (errors.isNotEmpty) problem = errors.toSet().join(' | ');
      debugPrint('COMMAND "$title": ${problem ?? 'ok'}');
      if (problem != null) problems.add('$title: $problem');
    }
    expect(problems, isEmpty, reason: problems.join('\n'));
  });
}
