// The terminal view's tab strip (WP-C; G-03, FR-003): several terminals per workspace, a "+" to
// open another, a close button per tab, and an empty state with New terminal once the last one is
// closed -- instead of the view quietly spawning a shell again. The strip is real chrome and follows
// the UI language; only the terminal grid stays left-to-right.
import 'dart:async';
import 'dart:typed_data';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_terminal_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/terminal/terminal_view.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:xterm/xterm.dart' as xterm;

class _Client extends HostdTerminalClient {
  _Client({this.connectError});
  final Object? connectError;
  final _out = StreamController<Uint8List>.broadcast();
  final _exit = StreamController<int>.broadcast();
  final _err = StreamController<String>.broadcast();
  bool disposed = false;

  @override
  Stream<Uint8List> get output => _out.stream;
  @override
  Stream<int> get exitCode => _exit.stream;
  @override
  Stream<String> get errors => _err.stream;
  @override
  Future<void> connect({required String rootPath, required int cols, required int rows}) async {
    if (connectError != null) throw connectError!;
  }

  @override
  void sendInput(Uint8List bytes) {}
  @override
  void resize(int cols, int rows) {}
  @override
  Future<void> dispose() async {
    disposed = true;
    await _out.close();
    await _exit.close();
    await _err.close();
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late IdeEventBus bus;
  late List<_Client> clients;
  Object? nextConnectError;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
    clients = [];
    nextConnectError = null;
  });

  tearDown(() async {
    await bus.close();
    await db.close();
  });

  Future<ProviderContainer> pump(WidgetTester tester, {Locale locale = const Locale('en')}) async {
    tester.view.physicalSize = const Size(1000, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          terminalNotifierProvider.overrideWith((ref) => TerminalNotifier(db, bus, clientFactory: () {
                final client = _Client(connectError: nextConnectError);
                clients.add(client);
                return client;
              })),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.engineerDark,
          locale: locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: SizedBox(width: 900, height: 300, child: TerminalView())),
        ),
      ),
    );
    final container = ProviderScope.containerOf(tester.element(find.byType(TerminalView)), listen: false);
    final workspaces = container.read(workspaceNotifierProvider.notifier);
    await tester.runAsync(() async {
      await workspaces.createWorkspace(id: 'ws', rootPath: '/r/ws', displayName: 'ws');
    });
    await workspaces.updateHostdRoots(const [HostdRoot(path: '/r/ws', trusted: true)]);
    await tester.pump();
    await tester.pump();
    await tester.pump();
    return container;
  }

  List<TerminalSessionState> sessions(ProviderContainer c) => c.read(terminalNotifierProvider).sessions;
  Finder tabOf(String id) => find.byKey(ValueKey('terminalTab:$id'));

  testWidgets('the first shell starts by itself and shows as "Terminal 1"', (tester) async {
    final c = await pump(tester);

    expect(sessions(c), hasLength(1));
    expect(find.text('Terminal 1'), findsOneWidget);
  });

  testWidgets('the grid is clipped to its own area, so a half-scrolled first line cannot paint over the tabs',
      (tester) async {
    await pump(tester);

    final clip = find.byKey(const ValueKey('terminalGridClip'));
    expect(tester.widget(clip), isA<ClipRect>());
    expect(find.descendant(of: clip, matching: find.byType(xterm.TerminalView)), findsOneWidget);
  });

  testWidgets('"+" opens another terminal and makes it the active tab', (tester) async {
    final c = await pump(tester);

    await tester.tap(find.byTooltip('New terminal'));
    await tester.pump();
    await tester.pump();

    expect(sessions(c), hasLength(2));
    expect(find.text('Terminal 2'), findsOneWidget);
    expect(c.read(terminalNotifierProvider).activeSessionId, sessions(c).last.id);
  });

  testWidgets('tapping a tab switches to that terminal', (tester) async {
    final c = await pump(tester);
    await tester.tap(find.byTooltip('New terminal'));
    await tester.pump();
    await tester.pump();
    final first = sessions(c).first.id;

    await tester.tap(find.descendant(of: tabOf(first), matching: find.text('Terminal 1')));
    await tester.pump();

    expect(c.read(terminalNotifierProvider).activeSessionId, first);
  });

  testWidgets('a tab\'s close button ends that terminal only', (tester) async {
    final c = await pump(tester);
    await tester.tap(find.byTooltip('New terminal'));
    await tester.pump();
    await tester.pump();
    final first = sessions(c).first.id;
    final second = sessions(c).last.id;

    await tester.tap(find.descendant(of: tabOf(second), matching: find.byTooltip('Close terminal')));
    await tester.pump();
    await tester.pump();

    expect(sessions(c).map((s) => s.id), [first]);
    expect(clients[1].disposed, isTrue);
    expect(clients[0].disposed, isFalse);
    expect(c.read(terminalNotifierProvider).activeSessionId, first);
  });

  testWidgets('closing the last terminal shows an empty state and does not respawn one', (tester) async {
    final c = await pump(tester);
    final only = sessions(c).single.id;

    await tester.tap(find.descendant(of: tabOf(only), matching: find.byTooltip('Close terminal')));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));

    expect(sessions(c), isEmpty);
    expect(find.text('No terminal is open in this workspace.'), findsOneWidget);
    expect(clients, hasLength(1), reason: 'the view must not start a shell the user did not ask for');

    await tester.tap(find.widgetWithText(TextButton, 'New terminal'));
    await tester.pump();
    await tester.pump();
    expect(sessions(c), hasLength(1));
  });

  testWidgets('a terminal that never started says so, not "Session ended."', (tester) async {
    nextConnectError = HostdTerminalUnavailable('daemon is not running');
    await pump(tester);

    expect(find.text("Couldn't start the terminal."), findsOneWidget);
    expect(find.text('Session ended.'), findsNothing);
    expect(find.text('Restart'), findsOneWidget);
  });

  testWidgets('a shell that ran and exited still says Session ended with its code', (tester) async {
    final c = await pump(tester);
    clients.first._exit.add(3);
    await tester.pump();
    await tester.pump();

    expect(sessions(c).single.exitCode, 3);
    expect(find.text('Session ended (exit code 3).'), findsOneWidget);
    expect(find.text("Couldn't start the terminal."), findsNothing);
  });

  testWidgets('the strip follows an Arabic UI (first tab on the right) while the grid stays LTR', (tester) async {
    final c = await pump(tester, locale: const Locale('ar'));
    await tester.tap(find.byTooltip('تيرمينال جديد'));
    await tester.pump();
    await tester.pump();
    final ids = sessions(c).map((s) => s.id).toList();

    expect(tester.getTopLeft(tabOf(ids[0])).dx, greaterThan(tester.getTopLeft(tabOf(ids[1])).dx));
    final gridContext = tester.element(find.byType(xterm.TerminalView));
    expect(Directionality.of(gridContext), TextDirection.ltr);
  });
}
