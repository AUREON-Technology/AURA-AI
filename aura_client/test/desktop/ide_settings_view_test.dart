/// The IDE's Settings view (redesign phase 1): drawn over the editor area inside the IDE. Since
/// 2026-12-13 it lists only the categories that do something (Commonly Used, Remote Control,
/// Account) and a link to the account settings; every account screen and connection that was
/// reachable through You stays reachable from here.
library;

import 'dart:async';

import 'package:aura_client/core/ai/inline_completion_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/theme/theme_mode_controller.dart';
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/editor/code_editor_view.dart';
import 'package:aura_client/desktop/editor/editor_tab_bar.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/explorer/explorer_panel.dart';
import 'package:aura_client/desktop/settings/ide_settings_view.dart';
import 'package:aura_client/desktop/shell/desktop_shell.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_switcher.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

class _Control extends Fake implements HostdControlClient {
  final calls = <bool>[];
  final terminalCalls = <bool>[];
  final approvalCalls = <bool>[];

  @override
  Future<bool> setRemoteLocalApproval(bool enabled) async {
    approvalCalls.add(enabled);
    return enabled;
  }

  @override
  Future<bool> setRemoteTerminal(bool enabled) async {
    terminalCalls.add(enabled);
    return enabled;
  }

  @override
  Future<bool> setRemoteControl(bool enabled) async {
    calls.add(enabled);
    return enabled;
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final app = IdeAppHarness()..register();
  final l10n = lookupAppLocalizations(const Locale('en'));

  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  Finder inSettings(Finder finder) => find.descendant(of: find.byType(IdeSettingsView), matching: finder);

  Finder settingsRow(String title) => inSettings(find.widgetWithText(AuraListTile, title));

  Finder category(IdeSettingsCategory c) => find.byKey(Key('ide-settings-category-${c.name}'));

  Future<void> tapAndSettle(WidgetTester tester, Finder finder) async {
    await tester.tap(finder);
    await settle(tester);
  }

  /// The rail's gear.
  Future<void> openSettings(WidgetTester tester) =>
      tapAndSettle(tester, find.byTooltip(l10n.ideActivitySettings));

  Future<void> press(WidgetTester tester, LogicalKeyboardKey key, {LogicalKeyboardKey? modifier}) async {
    final held = modifier ?? LogicalKeyboardKey.controlLeft;
    await tester.sendKeyDownEvent(held);
    await tester.sendKeyEvent(key);
    await tester.sendKeyUpEvent(held);
    await settle(tester);
  }

  /// Opens [path] with [content] already buffered, so nothing reads the disk (real file IO never
  /// completes in a widget test's fake clock).
  Future<void> openFile(WidgetTester tester, ProviderContainer container, String path, String content) async {
    if (container.read(workspaceNotifierProvider).activeWorkspace == null) {
      await container
          .read(workspaceNotifierProvider.notifier)
          .createWorkspace(id: 'ws-1', rootPath: '/tmp/ws-1', displayName: 'ws-1');
      await settle(tester);
    }
    final editor = container.read(editorNotifierProvider.notifier);
    editor.setContent(path, content);
    await editor.openTab(tabId: path, path: path, workspaceId: 'ws-1');
    await settle(tester);
  }

  /// The text field of the editor, whether or not it is on screen.
  EditableText editorField(WidgetTester tester) => tester.widget<EditableText>(
        find.descendant(
          of: find.byType(CodeEditorView, skipOffstage: false),
          matching: find.byType(EditableText, skipOffstage: false),
          skipOffstage: false,
        ),
      );

  testWidgets('Account rows open their routes', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: const Size(1400, 2000), (router, container) async {
      final shell = tester.state(find.byType(DesktopShell));
      await openSettings(tester);
      await tapAndSettle(tester, category(IdeSettingsCategory.account));

      final rows = {
        l10n.settingsProfileTitle: '/profile',
        l10n.appearanceTitle: '/appearance',
        l10n.planTitle: '/plan',
        l10n.signInMethodsTitle: '/sign-in-methods',
        l10n.twoStepTitle: '/two-step',
        l10n.serverEnvironmentTitle: '/server-environment',
        l10n.approvalsTitle: '/approvals',
        l10n.engineerPrefsTitle: '/engineer-preferences',
        l10n.settingsGithubTitle: '/github-connect',
        l10n.engineeringDaemonTitle: '/engineer-daemon',
        l10n.ideSettingsAllAccount: '/settings',
      };
      // Only where each tap lands matters here, not how the page it opens renders on a test host
      // with no server and no network images. A tap that lands on something else proves nothing.
      WidgetController.hitTestWarningShouldBeFatal = true;
      addTearDown(() => WidgetController.hitTestWarningShouldBeFatal = false);
      final landed = <String, String>{};
      final reportError = FlutterError.onError;
      FlutterError.onError = (_) {};
      try {
        for (final title in rows.keys) {
          await tapAndSettle(tester, settingsRow(title));
          landed[title] = location(router);
          router.go('/ide');
          await settle(tester);
        }
      } finally {
        FlutterError.onError = reportError;
      }

      expect(landed, rows);
      // Back in the same IDE, on the category that was left.
      expect(tester.state(find.byType(DesktopShell)), same(shell));
      expect(settingsRow(l10n.settingsProfileTitle), findsOneWidget);
    });
  });

  testWidgets('the Account profile row says sign-out is inside', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openSettings(tester);
      await tapAndSettle(tester, category(IdeSettingsCategory.account));

      expect(
        find.descendant(of: settingsRow(l10n.settingsProfileTitle), matching: find.textContaining('sign out')),
        findsOneWidget,
      );
    });
  });

  testWidgets('the Account workspace row opens the workspace switcher over the IDE', (tester) async {
    // There is no `/workspaces` screen: the switcher is how You reaches a workspace, too.
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      final shell = tester.state(find.byType(DesktopShell));
      await openSettings(tester);
      await tapAndSettle(tester, category(IdeSettingsCategory.account));

      await tapAndSettle(tester, settingsRow(l10n.workspaceTileTitle));
      expect(find.byType(WorkspaceSwitcher), findsOneWidget);

      Navigator.of(tester.element(find.byType(WorkspaceSwitcher))).pop();
      await settle(tester);
      expect(location(router), '/ide');
      expect(tester.state(find.byType(DesktopShell)), same(shell));
      expect(find.byType(IdeSettingsView), findsOneWidget);
    });
  });

  testWidgets('only the live categories are listed, then a link to the account settings', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openSettings(tester);

      const live = [
        IdeSettingsCategory.commonlyUsed,
        IdeSettingsCategory.remoteControl,
        IdeSettingsCategory.account,
        IdeSettingsCategory.updates,
      ];
      for (final c in IdeSettingsCategory.values) {
        expect(category(c), live.contains(c) ? findsOneWidget : findsNothing, reason: c.name);
      }
      final tops = [for (final c in live) tester.getTopLeft(category(c)).dy];
      expect(tops, [...tops]..sort());
      // Nothing greyed as "not built", the search box included.
      expect(inSettings(find.byType(AuraUnavailable)), findsNothing);
      expect(inSettings(find.text(l10n.ideSettingsSearch)), findsNothing);

      final more = find.byKey(const Key('ide-settings-more'));
      expect(tester.getTopLeft(more).dy, greaterThan(tops.last));
      final reportError = FlutterError.onError;
      FlutterError.onError = (_) {};
      try {
        await tapAndSettle(tester, more);
      } finally {
        FlutterError.onError = reportError;
      }
      expect(location(router), '/settings');
    });
  });

  testWidgets('Updates shows this build, the channel and the daemon', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: const Size(1400, 2000), (router, container) async {
      await openSettings(tester);
      await tapAndSettle(tester, category(IdeSettingsCategory.updates));

      // A test binary is a source build: it says so, and offers no channel to follow.
      expect(inSettings(find.text(l10n.updatesSourceBuild)), findsOneWidget);
      expect(inSettings(find.byKey(const ValueKey('updates-daemon-version'))), findsOneWidget);
      expect(inSettings(find.text(l10n.updatesTrust)), findsOneWidget);
    });
  });

  testWidgets('Account lists the connections: GitHub, this computer and the daemon', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: const Size(1400, 2000), (router, container) async {
      await openSettings(tester);
      await tapAndSettle(tester, category(IdeSettingsCategory.account));

      final heading = inSettings(find.byKey(const Key('ide-settings-connections')));
      expect(heading, findsOneWidget);
      for (final row in [
        settingsRow(l10n.settingsGithubTitle),
        inSettings(find.byKey(const Key('ide-settings-remote-control-row'))),
        settingsRow(l10n.engineeringDaemonTitle),
      ]) {
        expect(row, findsOneWidget);
        expect(tester.getTopLeft(row).dy, greaterThan(tester.getTopLeft(heading).dy));
      }

      // This computer's pairing is the Remote Control category, not another page.
      await tapAndSettle(tester, inSettings(find.byKey(const Key('ide-settings-remote-control-row'))));
      expect(container.read(layoutNotifierProvider).settingsCategory, IdeSettingsCategory.remoteControl);
      expect(location(router), '/ide');
    });
  });

  testWidgets('colour theme changes themeModeProvider', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openSettings(tester);

      for (final (label, mode) in [
        (l10n.themeLight, ThemeMode.light),
        (l10n.themeDark, ThemeMode.dark),
        (l10n.themeSystem, ThemeMode.system),
      ]) {
        await tapAndSettle(tester, find.byKey(const Key('ide-settings-color-theme')));
        await tapAndSettle(tester, find.text(label).last);
        expect(container.read(themeModeProvider), mode, reason: label);
      }
      expect(location(router), '/ide');
    });
  });

  testWidgets('Remote Control switches the running daemon, and the IDE stays', (tester) async {
    final control = _Control();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      hostd: HostdStatusSnapshot(reachable: true),
      control: control,
      (router, container) async {
        final shell = tester.state(find.byType(DesktopShell));
        await openSettings(tester);
        await tapAndSettle(tester, category(IdeSettingsCategory.remoteControl));

        await tapAndSettle(tester, inSettings(find.byType(Switch)).first);
        // Turning it on asks first; the answer must close the question, not a page under it.
        await tapAndSettle(tester, find.text(l10n.hostdRemoteControlConfirmAllow));

        expect(control.calls, [true]);
        expect(find.text(l10n.hostdRemoteControlConfirmTitle), findsNothing);
        expect(location(router), '/ide');
        expect(tester.state(find.byType(DesktopShell)), same(shell));
        expect(tester.widget<Switch>(inSettings(find.byType(Switch)).first).value, isTrue);
      },
    );
  });

  testWidgets('Remote Control offers "Allow terminal commands from phone", off, asking before it turns on',
      (tester) async {
    final control = _Control();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      hostd: HostdStatusSnapshot(reachable: true),
      control: control,
      (router, container) async {
        await openSettings(tester);
        await tapAndSettle(tester, category(IdeSettingsCategory.remoteControl));

        final terminal = inSettings(find.byKey(const Key('remote-terminal-switch')));
        expect(inSettings(find.text(l10n.ideRemoteTerminalTitle)), findsOneWidget);
        expect(tester.widget<Switch>(terminal).value, isFalse, reason: 'off by default');

        // Declining the question changes nothing.
        await tapAndSettle(tester, terminal);
        await tapAndSettle(tester, find.text(l10n.cancel));
        expect(control.terminalCalls, isEmpty);
        expect(tester.widget<Switch>(terminal).value, isFalse);

        await tapAndSettle(tester, terminal);
        await tapAndSettle(tester, find.text(l10n.hostdRemoteControlConfirmAllow));
        expect(control.terminalCalls, [true]);
        expect(control.calls, isEmpty, reason: 'a separate switch from remote control');
        expect(tester.widget<Switch>(terminal).value, isTrue);

        // Turning it off needs no question.
        await tapAndSettle(tester, terminal);
        expect(control.terminalCalls, [true, false]);
      },
    );
  });

  testWidgets('"Require approval for each action" is a switch, off by default, and there is no auto-approve',
      (tester) async {
    final control = _Control();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      hostd: HostdStatusSnapshot(reachable: true),
      control: control,
      (router, container) async {
        await openSettings(tester);
        await tapAndSettle(tester, category(IdeSettingsCategory.remoteControl));

        final row = inSettings(find.byKey(const Key('remote-approval-each-switch')));
        expect(inSettings(find.text(l10n.ideRemoteApprovalEachTitle)), findsOneWidget);
        expect(tester.widget<Switch>(row).value, isFalse, reason: 'off by default');
        expect(inSettings(find.textContaining(RegExp('auto-?approve', caseSensitive: false))), findsNothing);

        await tapAndSettle(tester, row);
        expect(control.approvalCalls, [true]);
        expect(control.calls, isEmpty);
        expect(control.terminalCalls, isEmpty);
        expect(tester.widget<Switch>(row).value, isTrue);

        await tapAndSettle(tester, row);
        expect(control.approvalCalls, [true, false]);
      },
    );
  });

  testWidgets('Remote Control without a daemon offers Start and the way to its settings, and no switch that needs it',
      (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openSettings(tester);
      await tapAndSettle(tester, category(IdeSettingsCategory.remoteControl));

      expect(inSettings(find.byKey(const Key('phone-ready-start'))), findsOneWidget);
      // "Start file access when AURA opens" is this app's own.
      expect(inSettings(find.byType(Switch)), findsOneWidget);
      expect(inSettings(find.byKey(const Key('file-access-with-app'))), findsOneWidget);

      await tapAndSettle(tester, settingsRow(l10n.engineeringDaemonTitle));
      expect(location(router), '/engineer-daemon');
    });
  });

  testWidgets('closing the settings tab returns to the open file unchanged', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openFile(tester, container, 'a.dart', 'void a() {}');
      await tester.enterText(
        find.descendant(of: find.byType(CodeEditorView), matching: find.byType(EditableText)),
        'void a() { edited(); }',
      );
      await settle(tester);
      final editorView = tester.state(find.byType(CodeEditorView));

      await openSettings(tester);
      expect(find.byType(IdeSettingsView), findsOneWidget);
      expect(find.byType(CodeEditorView), findsNothing);
      expect(find.byType(EditorTabBar), findsNothing);

      await tapAndSettle(tester, find.byTooltip(l10n.ideSettingsClose));

      expect(find.byType(IdeSettingsView), findsNothing);
      expect(tester.state(find.byType(CodeEditorView)), same(editorView));
      expect(editorField(tester).controller.text, 'void a() { edited(); }');
      final editor = container.read(editorNotifierProvider);
      expect(editor.activeTab?.path, 'a.dart');
      expect(editor.activeTab?.isDirty, isTrue);
      expect(container.read(editorNotifierProvider.notifier).contentFor('a.dart'), 'void a() { edited(); }');
    });
  });

  testWidgets('opening a file while settings is open shows the file', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openFile(tester, container, 'a.dart', 'void a() {}');

      await openSettings(tester);
      await openFile(tester, container, 'b.dart', 'void b() {}');
      expect(find.byType(IdeSettingsView), findsNothing);
      expect(editorField(tester).controller.text, 'void b() {}');

      // The file already on screen before Settings: the active tab does not change.
      final editor = container.read(editorNotifierProvider.notifier);
      await editor.markDirty('b.dart', true);
      await openSettings(tester);
      await editor.openTab(tabId: 'b.dart', path: 'b.dart', workspaceId: 'ws-1');
      await settle(tester);
      expect(find.byType(IdeSettingsView), findsNothing);
      expect(find.byType(CodeEditorView), findsOneWidget);

      // And switching tabs.
      await openSettings(tester);
      await editor.markDirty('a.dart', true);
      await editor.setActiveTab('a.dart');
      await settle(tester);
      expect(find.byType(IdeSettingsView), findsNothing);
    });
  });

  for (final (platform, modifier) in [
    (TargetPlatform.windows, LogicalKeyboardKey.controlLeft),
    (TargetPlatform.linux, LogicalKeyboardKey.metaLeft),
  ]) {
    testWidgets('${modifier.keyLabel}+, opens Settings, and shortcuts keep working there', (tester) async {
      await app.withApp(tester, platform, (router, container) async {
        await openFile(tester, container, 'a.dart', 'void a() {}');
        await tester.tap(find.descendant(of: find.byType(CodeEditorView), matching: find.byType(EditableText)));
        await settle(tester);
        expect(editorField(tester).focusNode.hasFocus, isTrue);

        await press(tester, LogicalKeyboardKey.comma, modifier: modifier);
        expect(find.byType(IdeSettingsView), findsOneWidget);
        // Hidden, so it must not still be taking what is typed.
        expect(editorField(tester).focusNode.hasFocus, isFalse);

        expect(find.byType(ExplorerPanel), findsOneWidget);
        await press(tester, LogicalKeyboardKey.keyB);
        expect(find.byType(ExplorerPanel), findsNothing);

        // Settings is what is on top, so Close Editor closes it and not the hidden file.
        await press(tester, LogicalKeyboardKey.keyW);
        expect(find.byType(IdeSettingsView), findsNothing);
        expect(container.read(editorNotifierProvider).activeTab?.path, 'a.dart');
        // Ready to keep typing where it was left.
        expect(editorField(tester).focusNode.hasFocus, isTrue);

        // And the shortcuts still reach the IDE.
        await press(tester, LogicalKeyboardKey.comma, modifier: modifier);
        expect(find.byType(IdeSettingsView), findsOneWidget);
      });
    });
  }

  /// Puts the caret at the start of the open file, with the editor focused.
  Future<void> placeCaret(WidgetTester tester) async {
    await tester.tap(find.descendant(of: find.byType(CodeEditorView), matching: find.byType(EditableText)));
    await settle(tester);
    editorField(tester).controller.selection = const TextSelection.collapsed(offset: 0);
    await settle(tester);
  }

  void expectFileUntouched(WidgetTester tester, ProviderContainer container) {
    expect(editorField(tester).controller.text, 'void a() {}');
    expect(container.read(editorNotifierProvider.notifier).contentFor('a.dart'), 'void a() {}');
    expect(container.read(editorNotifierProvider).activeTab?.isDirty, isFalse);
  }

  testWidgets('Ctrl+Space under Settings neither sends nor changes the hidden file', (tester) async {
    var requests = 0;
    await app.withApp(
      tester,
      TargetPlatform.windows,
      completion: ({required prefix, required suffix, language}) async {
        requests++;
        return const InlineCompletionResult(text: 'GHOST', truncated: false);
      },
      (router, container) async {
        await openFile(tester, container, 'a.dart', 'void a() {}');
        await placeCaret(tester);
        await press(tester, LogicalKeyboardKey.comma);

        await press(tester, LogicalKeyboardKey.space);

        expect(requests, 0);
        expectFileUntouched(tester, container);

        // The same keys do complete once the file is on screen again.
        await tapAndSettle(tester, find.byTooltip(l10n.ideSettingsClose));
        await press(tester, LogicalKeyboardKey.space);
        expect(requests, 1);
        expect(editorField(tester).controller.text, 'GHOSTvoid a() {}');
      },
    );
  });

  testWidgets('a completion that arrives after Settings opens is dropped', (tester) async {
    final answer = Completer<InlineCompletionResult?>();
    var requests = 0;
    await app.withApp(
      tester,
      TargetPlatform.windows,
      completion: ({required prefix, required suffix, language}) {
        requests++;
        return answer.future;
      },
      (router, container) async {
        await openFile(tester, container, 'a.dart', 'void a() {}');
        await placeCaret(tester);
        await press(tester, LogicalKeyboardKey.space);
        expect(requests, 1);

        await press(tester, LogicalKeyboardKey.comma);
        answer.complete(const InlineCompletionResult(text: 'GHOST', truncated: false));
        await settle(tester);

        expectFileUntouched(tester, container);
      },
    );
  });

  testWidgets('the Close Editor command closes Settings first, with or without a file', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openSettings(tester);

      app.bus.publish(const ShowCommandPaletteRequested());
      await settle(tester);
      await tester.enterText(find.byType(TextField).last, l10n.ideCmdCloseEditor);
      await settle(tester);
      await tapAndSettle(tester, find.text(l10n.ideCmdCloseEditor).last);

      expect(find.byType(IdeSettingsView), findsNothing);
    });
  });

  testWidgets('in a narrow window the gear dismisses what floats over the editor', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: const Size(700, 600), (router, container) async {
      // Compact: the Explorer starts out floating over the editor area.
      expect(find.byType(ExplorerPanel), findsOneWidget);
      await openSettings(tester);
      expect(find.byType(ExplorerPanel), findsNothing);
      expect(find.byType(IdeSettingsView), findsOneWidget);

      container.read(layoutNotifierProvider.notifier).toggleSecondarySidebar();
      await settle(tester);
      expect(find.byType(AgentPanel), findsOneWidget);
      await openSettings(tester);
      expect(find.byType(AgentPanel), findsNothing);
      expect(find.byType(IdeSettingsView), findsOneWidget);
    });
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    testWidgets('every live category fits a narrow window — ${locale.languageCode}', (tester) async {
      await app.withApp(
        tester,
        TargetPlatform.windows,
        size: const Size(420, 420),
        locale: locale,
        hostd: HostdStatusSnapshot(reachable: true),
        control: _Control(),
        (router, container) async {
          final strings = lookupAppLocalizations(locale);
          await tapAndSettle(tester, find.byTooltip(strings.ideActivitySettings));
          // The bottom panel takes most of a short window.
          container.read(layoutNotifierProvider.notifier).toggleBottomPanel();
          await settle(tester);

          for (final c in const [
            IdeSettingsCategory.remoteControl,
            IdeSettingsCategory.account,
            IdeSettingsCategory.commonlyUsed,
          ]) {
            await tester.ensureVisible(category(c));
            await tapAndSettle(tester, category(c));
          }
          expect(find.byKey(const Key('ide-settings-color-theme')), findsOneWidget);
        },
      );
    });
  }

  test('Settings is not part of the saved layout', () async {
    final layout = LayoutNotifier(app.db, app.bus);
    addTearDown(layout.dispose);
    app.bus.publish(const WorkspaceOpened('ws-1'));
    await pumpEventQueue();

    layout.openSettings(IdeSettingsCategory.account);
    expect(layout.state.showSettings, isTrue);
    expect(layout.state.settingsCategory, IdeSettingsCategory.account);
    layout.toggleBottomPanel(); // saves the layout while Settings is open
    await pumpEventQueue();

    final reopened = LayoutNotifier(app.db, app.bus);
    addTearDown(reopened.dispose);
    app.bus.publish(const WorkspaceOpened('ws-1'));
    await pumpEventQueue();
    expect(reopened.state.showBottomPanel, isTrue);
    expect(reopened.state.showSettings, isFalse);

    layout.openSettings();
    expect(layout.state.settingsCategory, IdeSettingsCategory.commonlyUsed);
    layout.closeSettings();
    expect(layout.state.showSettings, isFalse);
  });
}
