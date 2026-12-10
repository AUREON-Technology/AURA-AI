/// The IDE's rail (redesign phase 1, design: docs/design/aura-ide/main-window.jpg).
///
/// Explorer, Source Control and Tasks are live; Connectors, Test & Debug, Search, Remote Explorer and
/// Extensions are drawn but unavailable; Settings is at the foot. Source Control carries the count
/// of changed files plus agent tasks. Go to File and the bottom panel left the rail, so their
/// commands are checked here: removing the item must not remove the way there.
///
/// UX_BASELINE_AUDIT.md F-02 is why each rule is pinned: the bar once carried a control wired to
/// an empty callback. An icon-only bar also needs a tooltip per item and selection exposed to
/// semantics, not only as a tint.
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' show hostdControlClientProvider;
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/control_center/control_center_notifier.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/activity_bar.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/git_notifier.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show waitingTaskCountProvider;
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _explorer = 'Explorer (Ctrl+B)';
const _sourceControl = 'Source Control';
const _tasks = 'Tasks';
const _settings = 'Settings and sign out';
const _unavailable = ['Connectors', 'Test & Debug', 'Search', 'Remote Explorer', 'Extensions'];

/// A GitNotifier whose state is set directly: [changed] files in the folder [workspaceId].
class _Git extends GitNotifier {
  _Git(IdeEventBus bus, {required String workspaceId, required int changed}) : super(bus, HostdControlClient()) {
    state = GitState(
      workspaceId: workspaceId,
      branch: 'main',
      files: List.generate(
        changed,
        (i) => GitFileChange(path: 'lib/f$i.dart', indexStatus: ' ', worktreeStatus: 'M', staged: false),
      ),
    );
  }
}

class _Tasks extends ControlCenterNotifier {
  _Tasks(int count) : super(HostdControlClient()) {
    state = ControlCenterState(
      tasks: List.generate(
        count,
        (i) => ControlCenterTask(taskKey: 't$i', branch: 'aura/t$i', worktreePath: '/tmp/t$i', parentRoot: '/tmp/p'),
      ),
    );
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late IdeEventBus bus;
  late List<IdeEvent> published;
  late WidgetRef ref;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
    published = <IdeEvent>[];
    bus.stream.listen(published.add);
  });

  tearDown(() async {
    await bus.close();
    await db.close();
  });

  /// `workspaceNotifierProvider` is overridden rather than left to its own factory because that
  /// factory also listens to `hostdStatusProvider`, which polls a real daemon.
  Future<ProviderContainer> pumpBar(
    WidgetTester tester, {
    double height = 720,
    int changed = 0,
    int tasks = 0,
    int waiting = 0,
    String gitWorkspace = 'ws-1',
    bool openFolder = true,
  }) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          hostdControlClientProvider.overrideWithValue(HostdControlClient() as dynamic),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
          gitNotifierProvider.overrideWith((ref) => _Git(bus, workspaceId: gitWorkspace, changed: changed)),
          controlCenterNotifierProvider.overrideWith((ref) => _Tasks(tasks)),
          // The server's tasks that wait for the person; the real provider reads the network.
          waitingTaskCountProvider.overrideWith((ref) => waiting),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.engineerDark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Align(
              alignment: AlignmentDirectional.topStart,
              child: SizedBox(
                height: height,
                width: 48,
                child: Consumer(
                  builder: (context, widgetRef, _) {
                    ref = widgetRef;
                    return const ActivityBar();
                  },
                ),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    final container = ProviderScope.containerOf(tester.element(find.byType(ActivityBar)), listen: false);
    if (openFolder) {
      await container
          .read(workspaceNotifierProvider.notifier)
          .createWorkspace(id: 'ws-1', rootPath: '/tmp/ws-1', displayName: 'ws-1');
      await tester.pumpAndSettle();
    }
    return container;
  }

  Finder unavailable(String label) =>
      find.byWidgetPredicate((w) => w is AuraUnavailable && w.label == label, description: 'unavailable "$label"');

  Semantics semanticsOf(WidgetTester tester, String tooltip) => tester.widget<Semantics>(
        find.ancestor(of: find.byTooltip(tooltip), matching: find.byType(Semantics)).first,
      );

  testWidgets('the items, in order, with Settings at the foot', (tester) async {
    await pumpBar(tester);

    final tops = [
      tester.getTopLeft(find.byTooltip(_explorer)).dy,
      tester.getTopLeft(find.byTooltip(_sourceControl)).dy,
      tester.getTopLeft(find.byTooltip(_tasks)).dy,
      for (final label in _unavailable) tester.getTopLeft(unavailable(label)).dy,
      tester.getTopLeft(find.byTooltip(_settings)).dy,
    ];
    expect(tops, [...tops]..sort(), reason: 'rail items out of order');
    expect(tops.toSet(), hasLength(9));
    // At the foot, not under the last item.
    final foot = tester.getBottomLeft(find.byType(ActivityBar)).dy;
    expect(tester.getBottomLeft(find.byTooltip(_settings)).dy, greaterThan(foot - 24));
    expect(find.byType(AuraUnavailable), findsNWidgets(_unavailable.length));

    for (final gone in const [
      'Go to File (Ctrl+P)',
      'AURA Agents (Ctrl+J)',
      'Terminal, Output & Problems (Ctrl+Shift+J)',
      'AURA Control Center',
    ]) {
      expect(find.byTooltip(gone), findsNothing, reason: gone);
    }
  });

  testWidgets('an unavailable item says so, announces as disabled and does nothing', (tester) async {
    final handle = tester.ensureSemantics();
    final container = await pumpBar(tester);
    final before = container.read(layoutNotifierProvider);
    published.clear();

    for (final label in _unavailable) {
      expect(
        find.descendant(of: unavailable(label), matching: find.byTooltip('Not available yet')),
        findsOneWidget,
        reason: label,
      );
      expect(
        tester.getSemantics(unavailable(label)),
        matchesSemantics(label: label, isButton: true, hasEnabledState: true, tooltip: 'Not available yet'),
        reason: label,
      );
      await tester.tap(unavailable(label), warnIfMissed: false);
      await tester.pumpAndSettle();
    }

    expect(container.read(layoutNotifierProvider), same(before));
    expect(published, isEmpty);
    handle.dispose();
  });

  testWidgets('Explorer and Source Control drive the sidebar', (tester) async {
    final container = await pumpBar(tester);
    LayoutState layout() => container.read(layoutNotifierProvider);

    await tester.tap(find.byTooltip(_sourceControl));
    await tester.pumpAndSettle();
    expect(layout().primarySidebarPanel, PrimarySidebarPanel.sourceControl);
    expect(layout().showPrimarySidebar, isTrue);

    await tester.tap(find.byTooltip(_explorer));
    await tester.pumpAndSettle();
    expect(layout().primarySidebarPanel, PrimarySidebarPanel.explorer);

    await tester.tap(find.byTooltip(_settings));
    await tester.pumpAndSettle();
    expect(published.whereType<ShowSettingsRequested>(), hasLength(1));
  });

  testWidgets('Tasks opens its panel, and a second click closes it (WP-04)', (tester) async {
    final container = await pumpBar(tester);
    LayoutState layout() => container.read(layoutNotifierProvider);

    await tester.tap(find.byTooltip(_tasks));
    await tester.pumpAndSettle();
    expect(layout().primarySidebarPanel, PrimarySidebarPanel.tasks);
    expect(layout().showPrimarySidebar, isTrue);
    expect(semanticsOf(tester, _tasks).properties.selected, isTrue);

    await tester.tap(find.byTooltip(_tasks));
    await tester.pumpAndSettle();
    expect(layout().showPrimarySidebar, isFalse);
  });

  testWidgets('Tasks badges only what waits for the person, and says so aloud', (tester) async {
    await pumpBar(tester, waiting: 2);
    expect(find.descendant(of: find.byTooltip(_tasks), matching: find.text('2')), findsOneWidget);
    expect(semanticsOf(tester, _tasks).properties.label, 'Tasks, 2 waiting for you');
  });

  testWidgets('with nothing waiting the Tasks item has no badge', (tester) async {
    await pumpBar(tester);
    expect(find.descendant(of: find.byTooltip(_tasks), matching: find.byType(Text)), findsNothing);
    expect(semanticsOf(tester, _tasks).properties.label, 'Tasks');
  });

  testWidgets('the gear shows selected while Settings is open, and keeps its category', (tester) async {
    final container = await pumpBar(tester);
    expect(semanticsOf(tester, _settings).properties.selected, isFalse);

    container.read(layoutNotifierProvider.notifier).openSettings(IdeSettingsCategory.account);
    await tester.pumpAndSettle();
    expect(semanticsOf(tester, _settings).properties.selected, isTrue);

    await tester.tap(find.byTooltip(_settings));
    await tester.pumpAndSettle();
    expect(published.whereType<ShowSettingsRequested>().single.category, IdeSettingsCategory.account);

    container.read(layoutNotifierProvider.notifier).closeSettings();
    await tester.pumpAndSettle();
    expect(semanticsOf(tester, _settings).properties.selected, isFalse);
    await tester.tap(find.byTooltip(_settings));
    await tester.pumpAndSettle();
    expect(published.whereType<ShowSettingsRequested>().last.category, IdeSettingsCategory.commonlyUsed);
  });

  testWidgets('selection is exposed to semantics, not only as a colour', (tester) async {
    await pumpBar(tester);

    final semantics = semanticsOf(tester, _explorer);
    expect(semantics.properties.button, isTrue);
    expect(semantics.properties.selected, isTrue);
    expect(semantics.properties.enabled, isTrue);
    expect(semantics.properties.label, 'Explorer');
    expect(semanticsOf(tester, _sourceControl).properties.selected, isFalse);
  });

  testWidgets('Source Control counts changed files plus agent tasks', (tester) async {
    await pumpBar(tester, changed: 2, tasks: 1);

    expect(find.descendant(of: find.byTooltip(_sourceControl), matching: find.text('3')), findsOneWidget);
    // Not a bare number read aloud.
    expect(semanticsOf(tester, _sourceControl).properties.label, 'Source Control, 3 pending items');
  });

  testWidgets('one pending item reads singular', (tester) async {
    await pumpBar(tester, tasks: 1);
    expect(semanticsOf(tester, _sourceControl).properties.label, 'Source Control, 1 pending item');
  });

  testWidgets('agent tasks count with no folder open', (tester) async {
    await pumpBar(tester, tasks: 2, changed: 5, openFolder: false);
    expect(find.descendant(of: find.byTooltip(_sourceControl), matching: find.text('2')), findsOneWidget);
  });

  testWidgets("another folder's changes are not counted", (tester) async {
    await pumpBar(tester, changed: 4, gitWorkspace: 'ws-old');
    expect(find.text('4'), findsNothing);
    expect(semanticsOf(tester, _sourceControl).properties.label, 'Source Control');
  });

  testWidgets('with nothing pending there is no badge at all', (tester) async {
    await pumpBar(tester);

    expect(find.descendant(of: find.byTooltip(_sourceControl), matching: find.byType(Text)), findsNothing);
    expect(semanticsOf(tester, _sourceControl).properties.label, 'Source Control');
  });

  testWidgets('a large count is capped rather than widening the bar', (tester) async {
    await pumpBar(tester, changed: 150);

    expect(find.text('99+'), findsOneWidget);
    // The exact count still reaches a screen reader; only the glyph is capped.
    expect(semanticsOf(tester, _sourceControl).properties.label, 'Source Control, 150 pending items');
  });

  testWidgets('a short window scrolls the items and keeps Settings on screen', (tester) async {
    await pumpBar(tester, height: 260);

    expect(tester.takeException(), isNull);
    expect(find.byTooltip(_settings).hitTestable(), findsOneWidget);
    await tester.ensureVisible(unavailable('Extensions'));
    await tester.pumpAndSettle();
    expect(tester.getBottomLeft(unavailable('Extensions')).dy, lessThanOrEqualTo(260));
  });

  AuraCommandItem command(String id) => buildDesktopCommands(ref, platform: TargetPlatform.windows)
      .firstWhere((c) => c.id == id);

  testWidgets('Go to File is still there as a command, and says why it cannot run', (tester) async {
    await pumpBar(tester, openFolder: false);
    expect(command('file.goToFile').isEnabled, isFalse);
    expect(command('file.goToFile').disabledReason, isNotNull);

    await ref
        .read(workspaceNotifierProvider.notifier)
        .createWorkspace(id: 'ws-1', rootPath: '/tmp/ws-1', displayName: 'ws-1');
    await tester.pumpAndSettle();
    command('file.goToFile').onInvoke!();
    await tester.pump();
    expect(published.whereType<ShowQuickOpenRequested>(), hasLength(1));
  });

  testWidgets('View > Tasks shows the Tasks panel (WP-04)', (tester) async {
    final container = await pumpBar(tester);
    command('view.tasks').onInvoke!();
    await tester.pumpAndSettle();
    final layout = container.read(layoutNotifierProvider);
    expect(layout.primarySidebarPanel, PrimarySidebarPanel.tasks);
    expect(layout.showPrimarySidebar, isTrue);
  });

  testWidgets('the bottom panel is still toggled by its command', (tester) async {
    final container = await pumpBar(tester);
    expect(container.read(layoutNotifierProvider).showBottomPanel, isFalse);

    command('view.togglePanel').onInvoke!();
    await tester.pumpAndSettle();
    expect(container.read(layoutNotifierProvider).showBottomPanel, isTrue);

    command('view.togglePanel').onInvoke!();
    await tester.pumpAndSettle();
    expect(container.read(layoutNotifierProvider).showBottomPanel, isFalse);
  });
}
