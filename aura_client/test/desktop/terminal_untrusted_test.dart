// A folder the daemon has not been told to trust gets no terminal. The message used to say to
// trust it "from the Host panel", which the Explorer no longer shows once the daemon is paired;
// it now says where the switch is and has the button that opens it.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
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
import 'package:go_router/go_router.dart';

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

  Future<void> pumpUntrusted(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1000, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final router = GoRouter(routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => const Scaffold(body: SizedBox(width: 900, height: 300, child: TerminalView())),
      ),
      GoRoute(path: '/engineer-daemon', builder: (_, _) => const Scaffold(body: Text('the daemon page'))),
    ]);
    addTearDown(router.dispose);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
        ],
        child: MaterialApp.router(
          theme: AuraThemeV2.engineerDark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ),
    );
    final container = ProviderScope.containerOf(tester.element(find.byType(TerminalView)), listen: false);
    final workspaces = container.read(workspaceNotifierProvider.notifier);
    await tester.runAsync(() async {
      await workspaces.createWorkspace(id: 'ws', rootPath: '/r/ws', displayName: 'ws');
    });
    await workspaces.updateHostdRoots(const [HostdRoot(path: '/r/ws', trusted: false)]);
    await tester.pump();
    await tester.pump();
  }

  testWidgets('an untrusted folder says where to trust it, not at a panel that is not there', (tester) async {
    await pumpUntrusted(tester);

    final message = find.textContaining("isn't trusted");
    expect(message, findsOneWidget);
    expect(tester.widget<Text>(message).data, isNot(contains('Host panel')));
    expect(tester.widget<Text>(message).data, contains('file access settings'));
  });

  testWidgets('the message has a button that opens the daemon settings', (tester) async {
    await pumpUntrusted(tester);
    final l10n = lookupAppLocalizations(const Locale('en'));

    await tester.tap(find.text(l10n.hostFullSettings));
    await tester.pumpAndSettle();

    expect(find.text('the daemon page'), findsOneWidget);
  });
}
