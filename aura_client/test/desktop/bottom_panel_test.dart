/// The IDE's bottom panel (redesign phase 1, design: docs/design/aura-ide/bottom-panels.jpg).
///
/// Terminal, Problems, Debug Console, Output and Jobs are live, in that order; Ports and Comments are
/// drawn but unavailable; a close button hides the panel. Every way of asking for a tab (the
/// Ctrl+` event, the View menu's) must still open that tab after the reorder.
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/debug/debug_console_view.dart';
import 'package:aura_client/desktop/debug/debug_notifier.dart';
import 'package:aura_client/desktop/diagnostics/problems_panel.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/jobs/jobs_panel.dart';
import 'package:aura_client/desktop/output/output_panel.dart';
import 'package:aura_client/desktop/shell/bottom_panel.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/terminal/terminal_view.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _views = <BottomTab, Type>{
  BottomTab.terminal: TerminalView,
  BottomTab.problems: ProblemsPanel,
  BottomTab.debugConsole: DebugConsoleView,
  BottomTab.output: OutputPanel,
  BottomTab.jobs: JobsPanel,
};

const _names = <BottomTab, String>{
  BottomTab.terminal: 'Terminal',
  BottomTab.problems: 'Problems',
  BottomTab.debugConsole: 'Debug Console',
  BottomTab.output: 'Output',
  BottomTab.jobs: 'Jobs',
};

/// `DebugNotifier.dispose` calls `stop`, which then sets state on the disposed notifier. That is
/// not what these tests are about.
class _Debug extends DebugNotifier {
  @override
  Future<void> stop() async {}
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

  Future<ProviderContainer> pumpPanel(
    WidgetTester tester, {
    double width = 1100,
    Locale locale = const Locale('en'),
    ThemeData? theme,
  }) async {
    // Wider than the widest panel asked for, so [width] is what the panel really gets.
    tester.view.physicalSize = const Size(1200, 700);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          // No daemon, whatever this machine's config holds. (`dynamic`: the analyzer resolves the
          // provider's conditional export to the web stub.)
          hostdControlClientProvider.overrideWithValue(
            HostdControlClient(discoverEndpoint: () async => null) as dynamic,
          ),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
          debugNotifierProvider.overrideWith((ref) => _Debug()),
        ],
        child: MaterialApp(
          theme: theme ?? AuraThemeV2.engineerDark,
          locale: locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Align(
              alignment: AlignmentDirectional.topStart,
              child: SizedBox(width: width, height: 220, child: const BottomPanel()),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    return ProviderScope.containerOf(tester.element(find.byType(BottomPanel)), listen: false);
  }

  Finder unavailable(String label) =>
      find.byWidgetPredicate((w) => w is AuraUnavailable && w.label == label, description: 'unavailable "$label"');

  Finder tab(String name) => find.widgetWithText(Tab, name);

  void expectShown(BottomTab shown) {
    for (final entry in _views.entries) {
      expect(find.byType(entry.value), entry.key == shown ? findsOneWidget : findsNothing, reason: '$shown');
    }
  }

  testWidgets('Terminal, Problems, Debug Console, Output, Jobs, then Ports and Comments', (tester) async {
    await pumpPanel(tester);

    final lefts = [
      for (final name in _names.values) tester.getTopLeft(tab(name)).dx,
      tester.getTopLeft(unavailable('Ports')).dx,
      tester.getTopLeft(unavailable('Comments')).dx,
      tester.getTopLeft(find.byTooltip('Close panel')).dx,
    ];
    expect(lefts, [...lefts]..sort(), reason: 'tabs out of order');
    expect(lefts.toSet(), hasLength(8));
    expect(find.byType(Tab), findsNWidgets(5));
    expectShown(BottomTab.terminal);
  });

  testWidgets('each live tab opens its view', (tester) async {
    await pumpPanel(tester);

    for (final which in [BottomTab.problems, BottomTab.debugConsole, BottomTab.output, BottomTab.jobs, BottomTab.terminal]) {
      await tester.tap(tab(_names[which]!));
      await tester.pumpAndSettle();
      expectShown(which);
    }
  });

  testWidgets('Ports and Comments are unavailable: tapping them changes nothing', (tester) async {
    await pumpPanel(tester);

    for (final label in ['Ports', 'Comments']) {
      expect(
        find.descendant(of: unavailable(label), matching: find.byTooltip('Not available yet')),
        findsOneWidget,
        reason: label,
      );
      await tester.tap(unavailable(label), warnIfMissed: false);
      await tester.pumpAndSettle();
      expectShown(BottomTab.terminal);
    }
  });

  testWidgets('a request for a tab opens that tab', (tester) async {
    await pumpPanel(tester);

    for (final which in [BottomTab.output, BottomTab.jobs, BottomTab.debugConsole, BottomTab.problems, BottomTab.terminal]) {
      bus.publish(ShowBottomTabRequested(which));
      await tester.pumpAndSettle();
      expectShown(which);
    }

    bus.publish(const ShowBottomTabRequested(BottomTab.output));
    await tester.pumpAndSettle();
    bus.publish(const FocusTerminalRequested());
    await tester.pumpAndSettle();
    expectShown(BottomTab.terminal);
  });

  testWidgets('the close button hides the panel', (tester) async {
    final container = await pumpPanel(tester);
    container.read(layoutNotifierProvider.notifier).toggleBottomPanel();
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('Close panel'));
    await tester.pumpAndSettle();

    expect(container.read(layoutNotifierProvider).showBottomPanel, isFalse);
  });

  testWidgets('it takes the panel colour', (tester) async {
    await pumpPanel(tester);

    final background = tester.widget<Material>(
      find.descendant(of: find.byType(BottomPanel), matching: find.byType(Material)).first,
    );
    expect(background.color, AuraPalette.engineerDark.panel);
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    testWidgets('a narrow panel does not overflow, and keeps close reachable — ${locale.languageCode}',
        (tester) async {
      await pumpPanel(tester, width: 260, locale: locale);

      expect(tester.takeException(), isNull);
      final strings = lookupAppLocalizations(locale);
      expect(find.byTooltip(strings.ideClosePanel).hitTestable(), findsOneWidget);
      bus.publish(const ShowBottomTabRequested(BottomTab.output));
      await tester.pumpAndSettle();
      expect(find.byType(OutputPanel), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
