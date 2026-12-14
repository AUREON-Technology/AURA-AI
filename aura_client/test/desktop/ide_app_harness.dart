/// The app's real router, signed in and with no daemon, for tests that have to see where a tap in
/// the Desktop IDE actually lands.
library;

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/desktop/editor/providers/flutter_code_editor_provider.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/inbox/ide_inbox.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/onboarding/presentation/onboarding_gate.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'u1', email: 'a@example.com', displayName: 'A');

  @override
  Future<String?> getIdToken() async => null;
}

/// Profile asks who is signed in and how; the real one needs an initialised Firebase app.
class _Identity extends Fake implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  List<String> linkedProviders() => const ['password'];

  @override
  Future<List<SecondFactor>> secondFactors() async => const [];
}

class _Onboarded extends OnboardingGate {
  @override
  bool? build() => true;
}

/// Several short frames instead of `pumpAndSettle`: some of these pages show a spinner while a
/// request that a test host cannot answer is in flight.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

String location(GoRouter router) => router.routerDelegate.currentConfiguration.last.matchedLocation;

class IdeAppHarness {
  late AppDatabase db;
  late IdeEventBus bus;

  /// Registers the database and event bus every test gets its own copy of.
  void register() {
    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
      bus = IdeEventBus();
    });

    tearDown(() async {
      await bus.close();
      await db.close();
    });
  }

  /// Runs [body] against the real app router, signed in, on [platform].
  ///
  /// [hostd] is what the daemon's status poll reports (not running, by default) and [control] the
  /// control client; the default one finds no daemon, whatever this machine's config holds.
  /// [completion] answers the editor's inline completion requests instead of the backend, and
  /// [approvals] is what the daemon has waiting for one, and [held] the chats whose calls wait for
  /// the person (none by default: the real list reads the chats and the server's ledger).
  /// [overrides] are for providers the harness does not override itself.
  Future<void> withApp(
    WidgetTester tester,
    TargetPlatform platform,
    Future<void> Function(GoRouter router, ProviderContainer container) body, {
    Size size = const Size(1400, 900),
    Locale locale = const Locale('en'),
    HostdStatusSnapshot? hostd,
    Object? control,
    InlineCompletionRequester? completion,
    List<PendingApprovalSnapshot> approvals = const [],
    List<HeldApprovalGroup> held = const [],
    List<Override> overrides = const [],
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    debugDefaultTargetPlatformOverride = platform;
    try {
      final container = ProviderContainer(
        overrides: [
          authProvider.overrideWith(_SignedIn.new),
          identityServiceProvider.overrideWithValue(_Identity()),
          onboardingGateProvider.overrideWith(_Onboarded.new),
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
          hostdStatusProvider.overrideWith((ref) => Stream.value(hostd ?? HostdStatusSnapshot(reachable: false))),
          pendingApprovalsProvider.overrideWith((ref) => Stream.value(approvals)),
          ideHeldApprovalsProvider.overrideWith((ref) => held),
          // `dynamic`: the analyzer resolves the provider's conditional export to the web stub.
          hostdControlClientProvider.overrideWithValue(
            (control ?? HostdControlClient(discoverEndpoint: () async => null)) as dynamic,
          ),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
          if (completion != null)
            editorProviderProvider.overrideWithValue(FlutterCodeEditorProvider(requestInlineCompletion: completion)),
          ...overrides,
        ],
      );
      await container.read(authProvider.future);
      final router = container.read(routerProvider);
      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: MaterialApp.router(
            theme: AuraThemeV2.dark,
            locale: locale,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            routerConfig: router,
          ),
        ),
      );
      await settle(tester);

      await body(router, container);

      // Unmount inside the test so Drift's stream-close timers fire before the binding checks.
      await tester.pumpWidget(const SizedBox.shrink());
      container.dispose();
      await tester.pump(const Duration(seconds: 1));
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  }
}
