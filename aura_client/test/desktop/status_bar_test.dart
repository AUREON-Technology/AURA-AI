/// The IDE's status bar (redesign phase 1, design: docs/design/aura-ide/editor-file-open.jpg).
///
/// On the left the remote button, the branch and the error and warning counts; on the right the
/// editor readouts, approvals, updates, AURA and notifications. Pumped inside the real shell, so a
/// tap is checked by where it lands -- including in a narrow window, where panels float over the
/// editor and a panel opened behind one would change nothing the user can see.
library;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart' as contract;
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/diagnostics/diagnostics_notifier.dart';
import 'package:aura_client/desktop/diagnostics/problems_panel.dart';
import 'package:aura_client/desktop/editor/editor_abstraction.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/explorer/explorer_panel.dart';
import 'package:aura_client/desktop/git/git_panel.dart';
import 'package:aura_client/desktop/host/host_panel.dart';
import 'package:aura_client/desktop/settings/ide_settings_view.dart';
import 'package:aura_client/desktop/shell/bottom_panel.dart';
import 'package:aura_client/desktop/shell/status_bar.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/git_notifier.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

class _Control extends Fake implements HostdControlClient {
  final responses = <(String, bool)>[];

  @override
  Future<void> respondToApproval(String id, bool approved) async => responses.add((id, approved));
}

class _Diagnostics extends DiagnosticsNotifier {
  _Diagnostics(IdeEventBus bus, {required int errors, required int warnings, int infos = 0})
      : super(bus, contract.HostdControlClient()) {
    Diagnostic of(DiagnosticSeverity severity) => Diagnostic(
          range: const EditorRange(startLine: 1, startColumn: 1, endLine: 1, endColumn: 2),
          severity: severity,
          message: severity.name,
        );
    // Split over two files: the counts are over all of them.
    state = DiagnosticsState(
      detected: true,
      tool: 'dart_analyze',
      byFile: {
        'lib/a.dart': [for (var i = 0; i < errors; i++) of(DiagnosticSeverity.error)],
        'lib/b.dart': [
          for (var i = 0; i < warnings; i++) of(DiagnosticSeverity.warning),
          for (var i = 0; i < infos; i++) of(DiagnosticSeverity.info),
        ],
      },
    );
  }
}

class _Git extends GitNotifier {
  _Git(IdeEventBus bus, String branch) : super(bus, contract.HostdControlClient()) {
    state = GitState(branch: branch);
  }
}

const _update = AvailableUpdate(
  version: AppVersion(9, 9, 9),
  asset: _NoAsset(),
  isRollback: false,
);

class _NoAsset implements UpdateAsset {
  const _NoAsset();

  @override
  Uri get url => Uri.parse('https://example.invalid/aura.exe');

  @override
  String get sha256 => '';

  @override
  int? get size => null;
}

PendingApprovalSnapshot _approval(String id) => PendingApprovalSnapshot(
      id: id,
      kind: PendingApprovalKind.command,
      command: 'flutter pub get',
      cwd: '/tmp/ws-1',
      root: '/tmp/ws-1',
      requestedAt: DateTime(2026, 12, 5),
    );

final _connected = HostdStatusSnapshot(
  reachable: true,
  authenticated: true,
  backendConnected: true,
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final app = IdeAppHarness()..register();
  final l10n = lookupAppLocalizations(const Locale('en'));

  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  const narrow = Size(800, 600);

  Finder item(String name) => find.byKey(ValueKey('status-bar-$name'));

  Finder inItem(String name, Finder finder) => find.descendant(of: item(name), matching: finder);

  Override update(AvailableUpdate? value) => desktopUpdateProvider.overrideWith((ref) => Future.value(value));

  Override diagnostics({int errors = 0, int warnings = 0, int infos = 0}) => diagnosticsNotifierProvider
      .overrideWith((ref) => _Diagnostics(app.bus, errors: errors, warnings: warnings, infos: infos));

  Override branch(String name) => gitNotifierProvider.overrideWith((ref) => _Git(app.bus, name));

  List<PendingApprovalSnapshot> approvals(int count) => [for (var i = 0; i < count; i++) _approval('a$i')];

  /// A tap that lands on something else (a scrim, a floating panel) is a failure, not a warning.
  Future<void> tap(WidgetTester tester, Finder finder) async {
    WidgetController.hitTestWarningShouldBeFatal = true;
    try {
      await tester.tap(finder);
    } finally {
      WidgetController.hitTestWarningShouldBeFatal = false;
    }
    await settle(tester);
  }

  /// Opens [path] with [content] already buffered, so nothing reads the disk.
  Future<void> openFile(WidgetTester tester, ProviderContainer container, String path, String content) async {
    await container
        .read(workspaceNotifierProvider.notifier)
        .createWorkspace(id: 'ws-1', rootPath: '/tmp/ws-1', displayName: 'ws-1');
    await settle(tester);
    final editor = container.read(editorNotifierProvider.notifier);
    editor.setContent(path, content);
    await editor.openTab(tabId: path, path: path, workspaceId: 'ws-1');
    await settle(tester);
  }

  testWidgets('the remote button opens the Explorer, with the computer panel', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      container.read(layoutNotifierProvider.notifier).showSourceControlPanel();
      await settle(tester);
      expect(find.byType(HostPanel), findsNothing);

      await tap(tester, item('remote'));

      // No folder is open: the computer panel is there all the same.
      expect(find.byType(ExplorerPanel), findsOneWidget);
      expect(find.byType(HostPanel), findsOneWidget);

      // Pressing it again shows it still; it is not a toggle.
      await tap(tester, item('remote'));
      expect(find.byType(HostPanel), findsOneWidget);
    });
  });

  testWidgets('the remote button reaches the computer panel past a floating chat — narrow', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: narrow, (router, container) async {
      container.read(layoutNotifierProvider.notifier).toggleSecondarySidebar();
      await settle(tester);
      expect(find.byType(AgentPanel), findsOneWidget);

      await tap(tester, item('remote'));

      expect(find.byType(AgentPanel), findsNothing);
      expect(find.byType(HostPanel).hitTestable(), findsOneWidget);
    });
  });

  testWidgets('the remote button carries the connection state as its label and tooltip', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      hostd: HostdStatusSnapshot(
        reachable: true,
        authenticated: true,
        backendConnected: false,
        backendUrl: 'https://other.example.invalid',
      ),
      (router, container) async {
        // Another server than the app's own: the state says so, and offers pairing.
        expect(inItem('repair', find.text(l10n.ideStatusHostOtherServer)), findsOneWidget);
        // The server the computer is paired to stays on the bar.
        expect(inItem('backend', find.text('https://other.example.invalid')), findsOneWidget);
        // Cut short on a narrow bar, it is whole in its tooltip.
        expect(inItem('backend', find.byTooltip('https://other.example.invalid')), findsOneWidget);
      },
    );
    await app.withApp(tester, TargetPlatform.windows, hostd: _connected, (router, container) async {
      expect(inItem('remote', find.text(l10n.ideStatusHostConnected)), findsOneWidget);
      final tooltip = tester.widget<Tooltip>(
        find.descendant(of: item('remote'), matching: find.byType(Tooltip), matchRoot: true),
      );
      expect(tooltip.message, l10n.ideStatusHostConnected);
      expect(
        tester.getSemantics(item('remote')),
        isSemantics(
          label: l10n.ideStatusHostConnected,
          tooltip: l10n.ideStatusHostConnected,
          isButton: true,
          hasTapAction: true,
        ),
      );
    });
  });

  testWidgets('the branch opens Source Control', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, overrides: [branch('feature/loader')], (router, container) async {
      expect(inItem('branch', find.text('feature/loader')), findsOneWidget);
      expect(find.byType(GitPanel), findsNothing);

      await tap(tester, item('branch'));

      expect(find.byType(GitPanel), findsOneWidget);
    });
  });

  testWidgets('with no repository the branch item says so and still opens Source Control — narrow',
      (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: narrow, (router, container) async {
      expect(inItem('branch', find.text(l10n.ideStatusNoBranch)), findsOneWidget);
      container.read(layoutNotifierProvider.notifier).toggleSecondarySidebar();
      await settle(tester);

      await tap(tester, item('branch'));

      expect(find.byType(AgentPanel), findsNothing);
      expect(find.byType(GitPanel).hitTestable(), findsOneWidget);
    });
  });

  testWidgets('errors and warnings are the diagnostics counts, and open Problems', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [diagnostics(errors: 2, warnings: 3, infos: 4)],
      (router, container) async {
        expect(inItem('problems', find.text('2')), findsOneWidget);
        expect(inItem('problems', find.text('3')), findsOneWidget);
        expect(find.bySemanticsLabel(l10n.ideStatusProblems(2, 3)), findsOneWidget);
        expect(find.byType(BottomPanel), findsNothing);

        await tap(tester, item('problems'));
        expect(find.byType(ProblemsPanel), findsOneWidget);

        // Already open on another tab: it moves to Problems.
        app.bus.publish(const ShowBottomTabRequested(BottomTab.terminal));
        await settle(tester);
        expect(find.byType(ProblemsPanel), findsNothing);
        await tap(tester, item('problems'));
        expect(find.byType(ProblemsPanel), findsOneWidget);
      },
    );
  });

  testWidgets('errors and warnings open Problems past the floating panels — narrow', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: narrow, (router, container) async {
      // Compact: the Explorer starts out floating over the editor area.
      expect(find.byType(ExplorerPanel), findsOneWidget);
      expect(inItem('problems', find.text('0')), findsNWidgets(2));

      await tap(tester, item('problems'));

      expect(find.byType(ExplorerPanel), findsNothing);
      expect(find.byType(ProblemsPanel).hitTestable(), findsOneWidget);

      // And with the chat floating over a panel that is already open.
      app.bus.publish(const ShowBottomTabRequested(BottomTab.terminal));
      container.read(layoutNotifierProvider.notifier).toggleSecondarySidebar();
      await settle(tester);
      await tap(tester, item('problems'));
      expect(find.byType(AgentPanel), findsNothing);
      expect(find.byType(ProblemsPanel).hitTestable(), findsOneWidget);
    });
  });

  testWidgets('AURA opens Settings at Account', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await tap(tester, item('account'));

      expect(find.byType(IdeSettingsView), findsOneWidget);
      expect(container.read(layoutNotifierProvider).settingsCategory, IdeSettingsCategory.account);
      expect(find.widgetWithText(AuraListTile, l10n.settingsProfileTitle), findsOneWidget);
    });
  });

  testWidgets('AURA dismisses what floats over the editor — narrow', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, size: narrow, (router, container) async {
      expect(find.byType(ExplorerPanel), findsOneWidget);
      await tap(tester, item('account'));
      expect(find.byType(ExplorerPanel), findsNothing);
      expect(find.byType(IdeSettingsView).hitTestable(), findsOneWidget);
      expect(container.read(layoutNotifierProvider).settingsCategory, IdeSettingsCategory.account);

      container.read(layoutNotifierProvider.notifier).toggleSecondarySidebar();
      await settle(tester);
      await tap(tester, item('account'));
      expect(find.byType(AgentPanel), findsNothing);
      expect(find.byType(IdeSettingsView), findsOneWidget);
    });
  });

  testWidgets('the bell says there are no notifications', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      expect(find.text(l10n.ideStatusNoNotifications), findsNothing);

      await tap(tester, item('notifications'));

      expect(find.text(l10n.ideStatusNotifications), findsOneWidget);
      expect(find.text(l10n.ideStatusNoNotifications), findsOneWidget);

      await tap(tester, item('notifications'));
      expect(find.text(l10n.ideStatusNoNotifications), findsNothing);
    });
  });

  testWidgets('the bell lists an available update, which also stays on the bar', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, overrides: [update(_update)], (router, container) async {
      expect(inItem('update', find.text(l10n.ideStatusUpdateTo('9.9.9'))), findsOneWidget);

      await tap(tester, item('notifications'));
      expect(find.text(l10n.ideStatusUpdateAvailableTooltip('9.9.9')), findsOneWidget);
      expect(find.text(l10n.ideStatusNoNotifications), findsNothing);

      // Its button is the bar item's flow: it asks before anything is downloaded.
      await tap(tester, find.byKey(const ValueKey('status-bar-notification-update')));
      expect(find.byType(AlertDialog), findsOneWidget);
      expect(find.text(l10n.ideUpdateTitle('9.9.9')), findsOneWidget);
      await tap(tester, find.text(l10n.ideNotNow));
      expect(find.byType(AlertDialog), findsNothing);

      await tap(tester, item('update'));
      expect(find.text(l10n.ideUpdateTitle('9.9.9')), findsOneWidget);
    });
  });

  testWidgets('a failed update check is not "no new notifications"', (tester) async {
    var checks = 0;
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [
        desktopUpdateProvider.overrideWith((ref) async {
          checks++;
          throw UpdateSignatureException('no key');
        }),
      ],
      (router, container) async {
        await tap(tester, item('notifications'));
        expect(find.text(l10n.ideStatusNoNotifications), findsNothing);
        final before = checks;

        await tap(tester, find.byKey(const ValueKey('status-bar-notification-retry')));

        expect(checks, before + 1);
      },
    );
  });

  testWidgets('pending approvals open the dialog, which approves and closes', (tester) async {
    final control = _Control();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      size: narrow,
      control: control,
      approvals: approvals(1),
      (router, container) async {
        await tap(tester, item('approvals'));

        expect(find.text(l10n.idePendingApprovalsTitle), findsOneWidget);
        expect(find.text('flutter pub get'), findsOneWidget);

        await tap(tester, find.text(l10n.ideApprove));

        expect(control.responses, [('a0', true)]);
        expect(find.text(l10n.idePendingApprovalsTitle), findsNothing);
        expect(item('approvals'), findsNothing);
      },
    );
  });

  testWidgets('the readouts describe the open file, in the design order', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [update(_update)],
      approvals: approvals(2),
      (router, container) async {
        // No file: no readout of one. Tab settings is there, greyed.
        for (final name in ['position', 'encoding', 'line-ending', 'language']) {
          expect(item(name), findsNothing, reason: name);
        }
        final tabSettings = find.ancestor(of: find.text(l10n.ideStatusTabSettings), matching: find.byType(AuraUnavailable));
        expect(tabSettings, findsOneWidget);

        await openFile(tester, container, 'src/main.py', 'import torch\r\nimport data\r\n');
        await container.read(editorNotifierProvider.notifier).updateCursor('src/main.py', const EditorCursor(offset: 16));
        await settle(tester);

        expect(inItem('position', find.text(l10n.ideStatusLineColumn(2, 3))), findsOneWidget);
        expect(inItem('encoding', find.text('UTF-8')), findsOneWidget);
        expect(inItem('line-ending', find.text('CRLF')), findsOneWidget);
        expect(inItem('language', find.text('Python')), findsOneWidget);

        final order = [
          item('remote'),
          item('branch'),
          item('problems'),
          item('position'),
          tabSettings,
          item('encoding'),
          item('line-ending'),
          item('language'),
          item('approvals'),
          item('update'),
          item('account'),
          item('notifications'),
        ];
        final xs = [for (final finder in order) tester.getCenter(finder).dx];
        expect(xs, [...xs]..sort());
      },
    );
  });

  testWidgets('a file of no known language reads as plain text', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      await openFile(tester, container, 'NOTES', 'one line');

      expect(inItem('language', find.text(l10n.ideStatusPlainText)), findsOneWidget);
      // One line has no line ending to report.
      expect(item('line-ending'), findsNothing);
    });
  });

  testWidgets('the bar takes the background colour', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, (router, container) async {
      final palette = AuraPalette.of(tester.element(find.byType(StatusBar)));
      final fill = tester.widget<Material>(
        find.descendant(of: find.byType(StatusBar), matching: find.byType(Material)).first,
      );
      expect(fill.color, palette.background);
    });
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    for (final size in const [Size(1280, 800), narrow, Size(600, 500), Size(360, 600)]) {
      testWidgets('a full bar fits ${size.width.toInt()} wide — ${locale.languageCode}', (tester) async {
        final strings = lookupAppLocalizations(locale);
        await app.withApp(
          tester,
          TargetPlatform.windows,
          size: size,
          locale: locale,
          hostd: HostdStatusSnapshot(
            reachable: true,
            authenticated: true,
            backendUrl: 'https://a-rather-long-self-hosted-server.example.internal:8443',
          ),
          approvals: approvals(12),
          overrides: [
            update(_update),
            branch('feature/a-very-long-branch-name-that-goes-on'),
            diagnostics(errors: 120, warnings: 340),
          ],
          (router, container) async {
            // A file in the editor, but no folder: the bar is under test, and the Explorer would
            // only list one that is not there.
            final editor = container.read(editorNotifierProvider.notifier);
            editor.setContent('a.ps1', 'a\r\nb\n');
            await editor.openTab(tabId: 'a.ps1', path: 'a.ps1', workspaceId: 'ws-1');
            await settle(tester);
            expect(tester.takeException(), isNull);

            // Whatever the width, what can be acted on at either end is on screen.
            final screen = Offset.zero & size;
            for (final name in ['account', 'notifications', if (size.width >= 600) 'approvals']) {
              expect(screen.contains(tester.getCenter(item(name))), isTrue, reason: name);
              expect(item(name).hitTestable(), findsOneWidget, reason: name);
            }
            // Pairing to another server: the repair item takes the remote button's place.
            expect(item('repair').hitTestable(), findsOneWidget);
            // The bar mirrors in Arabic; the branch and the URL stay left to right.
            final remoteX = tester.getCenter(item('repair')).dx;
            final bellX = tester.getCenter(item('notifications')).dx;
            expect(locale.languageCode == 'ar' ? remoteX > bellX : remoteX < bellX, isTrue);
            for (final text in [
              'feature/a-very-long-branch-name-that-goes-on',
              'https://a-rather-long-self-hosted-server.example.internal:8443',
              'UTF-8',
            ]) {
              expect(tester.widget<Text>(find.text(text)).textDirection, TextDirection.ltr, reason: text);
            }

            await tap(tester, item('notifications'));
            expect(tester.takeException(), isNull);
            expect(find.text(strings.ideStatusNotifications).hitTestable(), findsOneWidget);
          },
        );
      });
    }
  }
}
