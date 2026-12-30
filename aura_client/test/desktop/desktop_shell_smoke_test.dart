/// M8.0 smoke check: does the Desktop IDE shell render at all?
///
/// Until this file, no test pumped `DesktopShell` itself — only individual
/// pieces (activity bar, layout notifier, explorer service). The shell is
/// gated to Windows and Linux (`isDesktopIde`, WP7), and a test host's default
/// target platform is neither, so the `/ide` route would render its "not
/// available" page and nothing would exercise the composed layout.
///
/// This pumps the real shell with the platform overridden to Windows, and again
/// to Linux (D-08b), at the
/// sizes the breakpoint logic distinguishes and in both text directions, then
/// visits every activity-bar destination, and the chat and the bottom panel from
/// the title bar's toggles. The assertion
/// is the absence of framework exceptions (layout overflow, unbounded
/// constraints, provider errors) — a rendering-level check, not a claim about
/// how the IDE looks or behaves on a real Windows or Linux machine.
///
/// It also pins behaviour the composed shell owns: below the wide breakpoint a
/// floating panel must not stop a click from reaching its destination; what the
/// editor area shows with no file open; the refreshes that make the rail's
/// Source Control badge right before the panel is opened; and each region's
/// colour. The rail's Agent item opens on its Chats tab, which reads only the
/// local chats here; its Tasks tab reads the server and is pumped with fakes in
/// agent_hub_panel_test.dart.
///
/// The daemon providers are overridden with a fixed "daemon not reachable"
/// snapshot, so nothing polls a real `aura_hostd`. That includes the control
/// client itself: it reads `control.json` from the real config directory
/// (`%APPDATA%/aura_hostd` on Windows, `$XDG_CONFIG_HOME/aura_hostd` or
/// `~/.aura_hostd` elsewhere). On a machine where the daemon has ever run, that
/// file exists, and its asynchronous read never completes inside the test's
/// fake-async zone -- Agent tasks then shows its loading spinner forever and
/// every test that opens it fails with "pumpAndSettle timed out" (seen on a
/// developer's Windows machine; reproduced on Linux by planting the file).
library;

import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/agent/agent_hub_panel.dart';
import 'package:aura_client/desktop/editor/editor_empty_state.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/explorer/explorer_panel.dart';
import 'package:aura_client/desktop/git/git_panel.dart';
import 'package:aura_client/desktop/host/host_panel.dart';
import 'package:aura_client/desktop/inbox/ide_inbox.dart';
import 'package:aura_client/desktop/shell/activity_bar.dart';
import 'package:aura_client/desktop/shell/bottom_panel.dart';
import 'package:aura_client/desktop/shell/desktop_breakpoint.dart';
import 'package:aura_client/desktop/shell/desktop_shell.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

/// The rail's live items, then the title bar's chat and panel toggles (all hidden to begin with).
const _destinations = [
  'Explorer (Ctrl+B)',
  'Search in files',
  'Source Control',
  'Agent',
  _showChat,
  _showPanel,
];

const _showChat = 'Show Chat';
const _showPanel = 'Show Panel';

/// A daemon that counts what it is asked: two changed files in any folder, and one agent task.
class _Counting extends HostdControlClient {
  _Counting() : super(discoverEndpoint: () async => null);

  /// The open folders git status was asked for (not the task's own parent project).
  final statusRoots = <String>[];
  int taskLists = 0;

  @override
  Future<Map<String, dynamic>> gitStatus({required String root}) async {
    if (root.startsWith('/tmp/ws-')) statusRoots.add(root);
    return {
      'branch': 'main',
      'upstream': null,
      'ahead': 0,
      'behind': 0,
      'files': <Map<String, dynamic>>[
        for (final path in ['a.dart', 'b.dart'])
          {'path': path, 'index_status': ' ', 'worktree_status': 'M', 'staged': false},
      ],
    };
  }

  @override
  Future<Map<String, dynamic>> gitBranches({required String root}) async => {'branches': <dynamic>[]};

  @override
  Future<List<Map<String, dynamic>>> tasksList() async {
    taskLists++;
    return [
      {'task_key': 't', 'branch': 'aura/t', 'worktree_path': '/tmp/t', 'parent_root': '/tmp/p'},
    ];
  }

  @override
  Future<Map<String, dynamic>> gitTaskDiffStat({required String taskKey, required String base}) async =>
      {'stat': '1 file changed'};
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late IdeEventBus bus;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
  });

  tearDown(() async {
    await bus.close();
    await db.close();
  });

  Future<void> pumpShell(
    WidgetTester tester, {
    required Size size,
    required TextDirection direction,
    HostdControlClient? control,
    ThemeData? theme,
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final router = GoRouter(
      initialLocation: '/ide',
      routes: [
        ShellRoute(
          builder: (context, state, child) => DesktopShell(child: child),
          routes: [
            GoRoute(
              path: '/ide',
              builder: (context, state) => const Center(child: Text('welcome')),
            ),
          ],
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          hostdStatusProvider.overrideWith(
            (ref) => Stream.value(HostdStatusSnapshot(reachable: false)),
          ),
          pendingApprovalsProvider.overrideWith((ref) => Stream.value(const [])),
          // The calls held in chats and the Agent panel's chat list: the real ones also ask the
          // server for its approval ledger.
          ideHeldApprovalsProvider.overrideWith((ref) => const []),
          engineerSessionsProvider.overrideWithValue(const AsyncData([])),
          // No daemon, whatever this machine's own config directory holds. (`dynamic`: the
          // analyzer resolves the provider's conditional export to the web stub; this test runs
          // on the VM, where it is this class.)
          hostdControlClientProvider.overrideWithValue(
            (control ?? HostdControlClient(discoverEndpoint: () async => null)) as dynamic,
          ),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
        ],
        child: MaterialApp.router(
          theme: theme ?? AuraThemeV2.dark,
          routerConfig: router,
          builder: (context, child) => Directionality(textDirection: direction, child: child!),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  /// The floating-panel scrim, present only while a sidebar floats over the
  /// editor (narrow windows).
  final scrim = find.byWidgetPredicate(
    (w) => w is Semantics && w.properties.label == 'Close panel',
  );

  /// Unmount inside the test so Drift's stream-close timer fires before the
  /// binding checks for pending timers.
  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump(const Duration(milliseconds: 1));
    await tester.pump(const Duration(milliseconds: 1));
  }

  /// Runs [body] against the shell with the platform forced to [platform] and
  /// hit-test misses fatal: a tap that lands on some other widget means the
  /// control is covered and a user could not click it either.
  Future<void> withShell(
    WidgetTester tester,
    TargetPlatform platform,
    Size size,
    TextDirection direction,
    Future<void> Function() body, {
    HostdControlClient? control,
    ThemeData? theme,
  }) async {
    debugDefaultTargetPlatformOverride = platform;
    WidgetController.hitTestWarningShouldBeFatal = true;
    try {
      expect(isDesktopIde, isTrue, reason: '${platform.name} is a Desktop IDE platform');
      await pumpShell(tester, size: size, direction: direction, control: control, theme: theme);
      expect(find.byType(DesktopShell), findsOneWidget);
      expect(tester.takeException(), isNull);
      await body();
      await unmount(tester);
    } finally {
      WidgetController.hitTestWarningShouldBeFatal = false;
      debugDefaultTargetPlatformOverride = null;
    }
  }

  Future<void> click(WidgetTester tester, String tooltip) async {
    final item = find.byTooltip(tooltip);
    expect(item, findsWidgets, reason: 'control "$tooltip" missing');
    await tester.tap(item.first);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull, reason: 'after clicking "$tooltip"');
  }

  const sizes = {
    'wide': Size(1920, 1080),
    'wide edge': Size(1280, 800),
    'standard': Size(1024, 700),
    'compact': Size(800, 600),
    // The runners' minimum window (NFR-001): everything must still open and fit.
    'minimum': kMinDesktopWindowSize,
  };

  // D-08b: the same checks on Linux, where the IDE now runs too.
  for (final platform in [TargetPlatform.windows, TargetPlatform.linux]) {
    for (final direction in TextDirection.values) {
      for (final entry in sizes.entries) {
        final size = entry.value;
        final label = '${size.width.toInt()}x${size.height.toInt()} (${entry.key}) ${direction.name}';

        testWidgets('shell renders and every destination opens, clicked back to back — ${platform.name} $label',
            (tester) async {
          await withShell(tester, platform, size, direction, () async {
            for (final tooltip in _destinations) {
              await click(tester, tooltip);
            }
          });
        });
      }

      // Below the wide breakpoint the AI panel floats over the primary sidebar.
      // A primary destination opened underneath it would change nothing the user
      // can see, so one click has to close the AI panel and show the
      // destination. Before the fix the scrim covered the activity bar and a
      // click only closed the AI panel: two clicks per destination. The title
      // bar's panel toggle does the same for the bottom panel, which would
      // otherwise open behind the scrim.
      for (final entry in {'standard': sizes['standard']!, 'compact': sizes['compact']!}.entries) {
        final label = '${entry.key} ${direction.name}';

        testWidgets('one click reaches Source Control, and the Agent panel, while the AI panel floats — ${platform.name} $label',
            (tester) async {
          await withShell(tester, platform, entry.value, direction, () async {
            await click(tester, _showChat);
            expect(find.byType(AgentPanel), findsOneWidget);
            expect(scrim, findsOneWidget);

            await click(tester, 'Source Control');
            expect(find.byType(AgentPanel), findsNothing);
            expect(find.byType(GitPanel), findsOneWidget);

            await click(tester, _showChat);
            await click(tester, 'Agent');
            expect(find.byType(AgentPanel), findsNothing);
            expect(find.byType(AgentHubPanel), findsOneWidget);
          });
        });

        testWidgets('one click reaches the bottom panel while the AI panel floats — ${platform.name} $label',
            (tester) async {
          await withShell(tester, platform, entry.value, direction, () async {
            await click(tester, _showChat);
            expect(find.byType(BottomPanel), findsNothing);

            await click(tester, _showPanel);
            expect(find.byType(AgentPanel), findsNothing);
            expect(find.byType(BottomPanel), findsOneWidget);
            expect(scrim, findsNothing);
          });
        });

        testWidgets('a bottom panel already open behind the AI panel is revealed, not closed — ${platform.name} $label',
            (tester) async {
          await withShell(tester, platform, entry.value, direction, () async {
            // In compact the Explorer floats too; start from nothing floating.
            final explorerFloats = scrim.evaluate().isNotEmpty;
            if (explorerFloats) await click(tester, 'Explorer (Ctrl+B)');
            await click(tester, _showPanel);
            await click(tester, _showChat);
            expect(scrim, findsOneWidget);

            // Covered, so the toggle offers to show it.
            await click(tester, _showPanel);
            expect(find.byType(AgentPanel), findsNothing);
            expect(find.byType(BottomPanel), findsOneWidget);
            expect(scrim, findsNothing);

            // Uncovered, it hides it again.
            await click(tester, 'Hide Panel');
            expect(find.byType(BottomPanel), findsNothing);
          });
        });
      }

      testWidgets('one click reaches the bottom panel while the Explorer floats — ${platform.name} compact ${direction.name}',
          (tester) async {
        await withShell(tester, platform, sizes['compact']!, direction, () async {
          // The Explorer is open by default (LayoutState.showPrimarySidebar), and
          // in compact the primary sidebar floats -- so it is already up.
          expect(find.byType(ExplorerPanel), findsOneWidget);
          expect(scrim, findsOneWidget, reason: 'the primary sidebar floats in compact');

          await click(tester, _showPanel);
          expect(scrim, findsNothing);
          expect(find.byType(ExplorerPanel), findsNothing);
          expect(find.byType(BottomPanel), findsOneWidget);
        });
      });

      testWidgets('clicking the scrim still closes the floating AI panel — ${platform.name} standard ${direction.name}',
          (tester) async {
        await withShell(tester, platform, sizes['standard']!, direction, () async {
          await click(tester, _showChat);
          expect(find.byType(AgentPanel), findsOneWidget);

          // Just inside the content area on its start side: scrim, not panel
          // (the floating AI panel sits at the end side) and not activity bar.
          final shell = tester.getRect(find.byType(DesktopShell));
          const inset = 48.0 + 20.0;
          final x = direction == TextDirection.ltr ? shell.left + inset : shell.right - inset;
          await tester.tapAt(Offset(x, shell.center.dy));
          await tester.pumpAndSettle();

          expect(find.byType(AgentPanel), findsNothing);
          expect(scrim, findsNothing);
        });
      });
    }
  }

  ProviderContainer containerOf(WidgetTester tester) =>
      ProviderScope.containerOf(tester.element(find.byType(DesktopShell)), listen: false);

  Future<void> openFolder(WidgetTester tester, String id) async {
    await containerOf(tester)
        .read(workspaceNotifierProvider.notifier)
        .createWorkspace(id: id, rootPath: '/tmp/$id', displayName: id);
    await tester.pumpAndSettle();
  }

  Future<void> share(WidgetTester tester, String id) async {
    await containerOf(tester)
        .read(workspaceNotifierProvider.notifier)
        .updateHostdRoots([HostdRoot(path: '/tmp/$id', trusted: false)]);
    await tester.pumpAndSettle();
  }

  for (final platform in [TargetPlatform.windows, TargetPlatform.linux]) {
    testWidgets('with no file open: the welcome page with no folder, the empty state with one — ${platform.name}',
        (tester) async {
      await withShell(tester, platform, sizes['wide']!, TextDirection.ltr, () async {
        expect(find.text('welcome'), findsOneWidget);
        expect(find.byType(EditorEmptyState), findsNothing);

        await openFolder(tester, 'ws-1');

        expect(find.text('welcome'), findsNothing);
        final empty = find.byType(EditorEmptyState);
        expect(find.descendant(of: empty, matching: find.text('AURA AI IDE')), findsOneWidget);
        expect(find.descendant(of: empty, matching: find.text('Code with Agent')), findsOneWidget);
        expect(find.descendant(of: empty, matching: find.text('Ctrl+L')), findsOneWidget);

        // What it says is true.
        expect(find.byType(AgentPanel), findsNothing);
        await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
        await tester.sendKeyEvent(LogicalKeyboardKey.keyL);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
        await tester.pumpAndSettle();
        expect(find.byType(AgentPanel), findsOneWidget);
      });
    });
  }

  testWidgets('the shortcuts still reach after the empty state and a file swap places', (tester) async {
    await withShell(tester, TargetPlatform.windows, sizes['wide']!, TextDirection.ltr, () async {
      bool chatShown() => find.byType(AgentPanel).evaluate().isNotEmpty;
      Future<void> ctrl(LogicalKeyboardKey key) async {
        await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
        await tester.sendKeyEvent(key);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
        await tester.pumpAndSettle();
      }

      await openFolder(tester, 'ws-1');
      final editor = containerOf(tester).read(editorNotifierProvider.notifier);
      // Buffered, so nothing reads the disk.
      editor.setContent('a.txt', 'text');
      await editor.openTab(tabId: 'a.txt', path: 'a.txt', workspaceId: 'ws-1');
      await tester.pumpAndSettle();
      expect(find.byType(EditorEmptyState), findsNothing);
      expect(find.text('welcome'), findsNothing);

      // With the file up and nothing clicked in it.
      await ctrl(LogicalKeyboardKey.keyJ);
      expect(chatShown(), isTrue, reason: 'Ctrl+J after the file replaced the empty state');
      await ctrl(LogicalKeyboardKey.keyJ);

      await ctrl(LogicalKeyboardKey.keyW);
      expect(find.byType(EditorEmptyState), findsOneWidget, reason: 'Ctrl+W closed the tab');
      await ctrl(LogicalKeyboardKey.keyL);
      expect(chatShown(), isTrue, reason: 'Ctrl+L after the file was closed');

      // Let the editor's debounced writes happen before the database closes.
      await tester.pump(const Duration(seconds: 2));
    });
  });

  for (final direction in TextDirection.values) {
    testWidgets('the empty state fits a short, compact window with the panel open — ${direction.name}',
        (tester) async {
      await withShell(tester, TargetPlatform.windows, const Size(700, 360), direction, () async {
        await openFolder(tester, 'ws-1');
        await click(tester, _showPanel);

        expect(find.byType(EditorEmptyState), findsOneWidget);
        expect(find.byType(BottomPanel), findsOneWidget);
        expect(tester.takeException(), isNull);
      });
    });
  }

  // A person who has raised the system text size must still reach every destination in the
  // smallest window.
  for (final direction in TextDirection.values) {
    testWidgets('minimum window at 1.5x text scale: every destination opens — ${direction.name}',
        (tester) async {
      tester.platformDispatcher.textScaleFactorTestValue = 1.5;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await withShell(tester, TargetPlatform.windows, kMinDesktopWindowSize, direction, () async {
        for (final tooltip in _destinations) {
          await click(tester, tooltip);
        }
        expect(tester.takeException(), isNull);
      });
    });
  }

  test('the Windows and Linux runners enforce the same minimum size as the shell', () {
    final w = kMinDesktopWindowSize.width.toInt();
    final h = kMinDesktopWindowSize.height.toInt();
    final windows = File('windows/runner/flutter_window.cpp').readAsStringSync();
    final linux = File('linux/runner/my_application.cc').readAsStringSync();
    expect(windows, contains('kMinWidth = $w;'));
    expect(windows, contains('kMinHeight = $h;'));
    expect(windows, contains('WM_GETMINMAXINFO'));
    expect(linux, contains('min_geometry.min_width = $w;'));
    expect(linux, contains('min_geometry.min_height = $h;'));
    expect(linux, contains('GDK_HINT_MIN_SIZE'));
  });

  testWidgets('Outline and Timeline are drawn in the Explorer, unavailable', (tester) async {
    await withShell(tester, TargetPlatform.windows, sizes['wide']!, TextDirection.ltr, () async {
      Finder header(String label) => find.byWidgetPredicate(
            (w) => w is AuraUnavailable && w.label == label,
            description: 'unavailable "$label"',
          );
      for (final folder in [false, true]) {
        if (folder) await openFolder(tester, 'ws-1');
        for (final label in ['Outline', 'Timeline']) {
          expect(
            find.descendant(of: find.byType(ExplorerPanel), matching: header(label)),
            findsOneWidget,
            reason: '$label, folder open: $folder',
          );
        }
        // Above the computer panel, Outline first.
        expect(tester.getTopLeft(header('Outline')).dy, lessThan(tester.getTopLeft(header('Timeline')).dy));
        expect(
          tester.getBottomLeft(header('Timeline')).dy,
          lessThanOrEqualTo(tester.getTopLeft(find.byType(HostPanel)).dy),
        );
      }
    });
  });

  testWidgets('opening a folder asks once for git status when it is shared, and not for agent tasks',
      (tester) async {
    final daemon = _Counting();
    Finder badge(String count) => find.descendant(of: find.byType(ActivityBar), matching: find.text(count));

    await withShell(tester, TargetPlatform.windows, sizes['wide']!, TextDirection.ltr, control: daemon, () async {
      await openFolder(tester, 'ws-1');
      // Not shared: the daemon is not asked about it.
      expect(daemon.statusRoots, isEmpty);
      expect(badge('2'), findsNothing);

      await share(tester, 'ws-1');
      expect(daemon.statusRoots, ['/tmp/ws-1']);
      // Two changed files, with Source Control never opened. The task is not counted there: it is
      // in the Agent panel's Tasks tab (2026-12-13).
      expect(find.byType(GitPanel), findsNothing);
      expect(badge('2'), findsOneWidget);

      // The daemon's status poll reports the same roots again and again.
      await share(tester, 'ws-1');
      expect(daemon.statusRoots, hasLength(1));

      // Another folder, not shared: its changes are unknown, so nothing is counted.
      await openFolder(tester, 'ws-2');
      expect(daemon.statusRoots, hasLength(1));
      expect(badge('2'), findsNothing);
      expect(daemon.taskLists, 0, reason: 'Source Control no longer lists the agent tasks');
    });
  });

  testWidgets('each region takes its colour from the theme', (tester) async {
    const palette = AuraPalette.engineerDark;
    Color? around(Finder finder) =>
        tester.widget<Material>(find.ancestor(of: finder, matching: find.byType(Material)).first).color;
    Color? inside(Finder finder) =>
        tester.widget<Material>(find.descendant(of: finder, matching: find.byType(Material)).first).color;

    await withShell(
      tester,
      TargetPlatform.windows,
      sizes['wide']!,
      TextDirection.ltr,
      theme: AuraThemeV2.engineerDark,
      () async {
        expect(around(find.byType(ExplorerPanel)), palette.background);
        expect(inside(find.byType(ActivityBar)), palette.background);

        await openFolder(tester, 'ws-1');
        expect(around(find.byType(EditorEmptyState)), palette.surface);

        await click(tester, _showPanel);
        expect(inside(find.byType(BottomPanel)), palette.panel);

        await click(tester, _showChat);
        expect(around(find.byType(AgentPanel)), palette.panel);

        await click(tester, 'Source Control');
        expect(around(find.byType(GitPanel)), palette.background);
      },
    );
  });
}
