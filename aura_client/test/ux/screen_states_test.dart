/// FR-001 / UI-007 / UI-017 / UI-026: every principal screen has a loading, an empty and an
/// error-with-Retry state, and a load error never shows the exception's own text. Each screen
/// is pumped for real (UI-017: no test pumped OnboardingPage, MemoryPage, KnowledgeCenterPage or
/// the notification centre), with only the data edge faked.
library;

import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/ai/knowledge/knowledge_center.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/approvals/data/approvals_history.dart';
import 'package:aura_client/features/approvals/presentation/approvals_page.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/memory_repository.dart';
import 'package:aura_client/features/chat/presentation/chat_page.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_center_page.dart';
import 'package:aura_client/features/memory/presentation/memory_page.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/features/onboarding/presentation/onboarding_gate.dart';
import 'package:aura_client/features/onboarding/presentation/onboarding_page.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// What a gateway leaks when a database behind it is down. None of it may reach a screen.
const _leak = 'psycopg2.OperationalError: connection to server at 10.0.3.7';

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

Widget _app(Widget home, {ThemeData? theme}) => MaterialApp(
  theme: theme ?? AuraThemeV2.light,
  localizationsDelegates: AppLocalizations.localizationsDelegates,
  supportedLocales: AppLocalizations.supportedLocales,
  home: home,
);

void _phone(WidgetTester tester) {
  tester.view.physicalSize = const Size(500, 1000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
}

/// Pumps real time in small steps. `pumpAndSettle` never returns on a screen with a looping
/// animation (the knowledge skeleton shimmer), so it cannot be the way these tests wait.
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    // Real time too: the network layer awaits platform plugins that only answer outside the
    // test's fake clock.
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 25)),
    );
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// A button the screen reader can reach, found the way a user of one would: by its semantics.
Finder _retry({bool skipOffstage = true}) =>
    find.widgetWithText(AuraButton, 'Retry', skipOffstage: skipOffstage);

void main() {
  setUpAll(() async {
    // Real time passes in _settle; without this the theme's fonts would be fetched over the network.
    GoogleFonts.config.allowRuntimeFetching = false;
    await EncryptionService.init();
  });

  group('Knowledge Center', () {
    late int listCalls;
    late bool failing;

    MockClient gateway() => MockClient((request) async {
      if (request.url.path.endsWith('/cag')) {
        return http.Response(
          jsonEncode({'enabled': false, 'tokens': 0, 'budget': 0}),
          200,
        );
      }
      listCalls++;
      if (failing) {
        return http.Response(jsonEncode({'message': _leak, 'error': 'internal'}), 500);
      }
      return http.Response(jsonEncode({'documents': const []}), 200);
    });

    Future<void> pump(WidgetTester tester) async {
      _phone(tester);
      listCalls = 0;
      final client = gateway();
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
            knowledgeCenterProvider.overrideWith(
              (ref) => KnowledgeCenter(ref, httpClient: client),
            ),
          ],
          child: _app(const KnowledgeCenterPage()),
        ),
      );
    }

    testWidgets('loading shows a skeleton', (tester) async {
      failing = false;
      await pump(tester);
      await tester.pump();
      expect(
        find.byType(AuraSkeletonCard, skipOffstage: false),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox.shrink());
    });

    testWidgets('empty library says so and offers no Retry', (tester) async {
      failing = false;
      await pump(tester);
      await _settle(tester);
      expect(
        find.text(
          AppLocalizationsEn().knowledgeEmptyTitle,
          skipOffstage: false,
        ),
        findsOneWidget,
      );
      expect(_retry(skipOffstage: false), findsNothing);
    });

    testWidgets(
      'a failed load shows a failure view with Retry, never the raw message',
      (tester) async {
        failing = true;
        await pump(tester);
        await _settle(tester);

        expect(
          find.byType(AuraFailureView, skipOffstage: false),
          findsOneWidget,
        );
        expect(
          find.textContaining('psycopg2', skipOffstage: false),
          findsNothing,
          reason: 'the gateway\'s own text leaked',
        );
        expect(
          find.textContaining('10.0.3.7', skipOffstage: false),
          findsNothing,
        );
        expect(_retry(skipOffstage: false), findsOneWidget);

        failing = false;
        final before = listCalls;
        await tester.ensureVisible(_retry(skipOffstage: false));
        await tester.tap(_retry(skipOffstage: false));
        await _settle(tester);
        expect(listCalls, greaterThan(before), reason: 'Retry must re-query');
        expect(find.byType(AuraFailureView, skipOffstage: false), findsNothing);
        expect(
          find.text(
            AppLocalizationsEn().knowledgeEmptyTitle,
            skipOffstage: false,
          ),
          findsOneWidget,
        );
      },
    );
  });

  group('Notification centre', () {
    late int loads;
    late bool failing;

    Future<void> open(
      WidgetTester tester, {
      required bool failFirst,
      bool empty = true,
      Completer<List<AppNotification>>? hold,
    }) async {
      _phone(tester);
      loads = 0;
      failing = failFirst;
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            serverInboxProvider.overrideWith((ref) async => ServerInbox.empty),
            notificationsLastReadProvider.overrideWith((ref) async => null),
            notificationsProvider.overrideWith((ref) {
              loads++;
              if (hold != null) return Stream.fromFuture(hold.future);
              if (failing) {
                return Stream<List<AppNotification>>.error(Exception(_leak));
              }
              return Stream.value(const <AppNotification>[]);
            }),
          ],
          child: _app(
            const Scaffold(body: Center(child: NotificationBellIcon())),
          ),
        ),
      );
      await tester.tap(find.byType(NotificationBellIcon));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
    }

    testWidgets('loading shows a spinner', (tester) async {
      final hold = Completer<List<AppNotification>>();
      await open(tester, failFirst: false, hold: hold);
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      hold.complete(const []);
      await tester.pumpAndSettle();
    });

    testWidgets('empty says so', (tester) async {
      await open(tester, failFirst: false);
      await tester.pumpAndSettle();
      expect(
        find.text(AppLocalizationsEn().notificationsEmptyTitle),
        findsOneWidget,
      );
    });

    testWidgets(
      'an error offers Retry that re-queries, and hides the raw message',
      (tester) async {
        await open(tester, failFirst: true);
        await tester.pumpAndSettle();
        expect(find.textContaining('psycopg2'), findsNothing);
        expect(_retry(), findsOneWidget);

        failing = false;
        final before = loads;
        await tester.tap(_retry());
        await tester.pumpAndSettle();
        expect(loads, greaterThan(before), reason: 'Retry must re-query');
        expect(
          find.text(AppLocalizationsEn().notificationsEmptyTitle),
          findsOneWidget,
        );
      },
    );
  });

  group('Approvals', () {
    testWidgets('empty history is a state view, not a bare line of text', (
      tester,
    ) async {
      _phone(tester);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            approvalsHistoryClientProvider.overrideWithValue(_EmptyHistory()),
            heldApprovalsProvider.overrideWithValue(const []),
          ],
          child: _app(const ApprovalsPage()),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('approvals-empty')), findsOneWidget);
      expect(find.byType(AuraEmptyState), findsOneWidget);
    });
  });

  group('Memory', () {
    late _FakeMemory repo;

    Future<void> pump(
      WidgetTester tester, {
      required List<Object> script,
    }) async {
      _phone(tester);
      final db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            databaseProvider.overrideWithValue(db),
            memoryRepositoryProvider.overrideWith(
              (ref) => repo = _FakeMemory(db, ref, script),
            ),
          ],
          child: _app(const MemoryPage()),
        ),
      );
    }

    testWidgets('loading shows a spinner', (tester) async {
      final hold = Completer<List<MemoryItem>>();
      await pump(tester, script: [hold.future]);
      await tester.pump();
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      hold.complete(const []);
      await tester.pumpAndSettle();
    });

    testWidgets('empty says so', (tester) async {
      await pump(tester, script: [const <MemoryItem>[]]);
      await tester.pumpAndSettle();
      expect(find.text(AppLocalizationsEn().memoryEmptyTitle), findsOneWidget);
    });

    testWidgets(
      'an error offers Retry that re-queries, and hides the raw message',
      (tester) async {
        await pump(tester, script: [Exception(_leak), const <MemoryItem>[]]);
        await tester.pumpAndSettle();
        expect(find.textContaining('psycopg2'), findsNothing);
        expect(_retry(), findsOneWidget);

        await tester.tap(_retry());
        await tester.pumpAndSettle();
        expect(repo.syncs, 2);
        expect(
          find.text(AppLocalizationsEn().memoryEmptyTitle),
          findsOneWidget,
        );
      },
    );

    testWidgets('the add button has a name for screen readers and a tooltip (MOB-3)', (tester) async {
      final semantics = tester.ensureSemantics();
      await pump(tester, script: [const <MemoryItem>[]]);
      await tester.pumpAndSettle();
      final label = AppLocalizationsEn().memoryAddTooltip;
      expect(find.byTooltip(label), findsOneWidget);
      final node = tester.getSemantics(find.byTooltip(label)).getSemanticsData();
      expect(node.tooltip, label);
      expect(node.flagsCollection.isButton, isTrue);
      semantics.dispose();
    });
  });

  group('Copilot chat', () {
    late int loads;
    late bool failing;
    late AppDatabase db;

    Future<void> pump(WidgetTester tester, {required bool failFirst}) async {
      _phone(tester);
      loads = 0;
      failing = failFirst;
      db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      final container = ProviderContainer(
        // Riverpod 3 re-runs a failed provider on a backoff, showing a spinner meanwhile; the
        // error state under test is what remains once it gives up, so do not wait for that.
        retry: (_, _) => null,
        overrides: [
          databaseProvider.overrideWithValue(db),
          tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
          agentsProvider.overrideWith(
            (ref) async => const [
              AgentInfo(id: 'orchestrator', description: '', version: '1'),
            ],
          ),
          chatMessagesStreamProvider.overrideWith((ref, id) {
            loads++;
            if (failing) return Stream<List<Message>>.error(Exception(_leak));
            return Stream.value(const <Message>[]);
          }),
        ],
      );
      addTearDown(container.dispose);
      container.read(activeAgentIdProvider.notifier).setAgent('orchestrator');
      await tester.pumpWidget(
        UncontrolledProviderScope(
          container: container,
          child: _app(const ChatPage()),
        ),
      );
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    Future<void> unmount(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump(const Duration(milliseconds: 1));
    }

    testWidgets(
      'a load error offers Retry that re-queries, and hides the raw message',
      (tester) async {
        await pump(tester, failFirst: true);
        expect(find.textContaining('psycopg2'), findsNothing);
        expect(_retry(), findsOneWidget);

        failing = false;
        final before = loads;
        await tester.tap(_retry());
        for (var i = 0; i < 5; i++) {
          await tester.pump(const Duration(milliseconds: 100));
        }
        expect(loads, greaterThan(before), reason: 'Retry must re-query');
        expect(_retry(), findsNothing);
        await unmount(tester);
      },
    );
  });

  group('Onboarding', () {
    Future<GoRouter> pump(WidgetTester tester, _Gate gate) async {
      _phone(tester);
      final router = GoRouter(
        routes: [
          GoRoute(path: '/', builder: (_, _) => const OnboardingPage()),
          GoRoute(path: '/chat', builder: (_, _) => const Text('landed')),
          GoRoute(path: '/ide', builder: (_, _) => const Text('landed')),
          GoRoute(path: '/home', builder: (_, _) => const Text('landed')),
        ],
      );
      addTearDown(router.dispose);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [onboardingGateProvider.overrideWith(() => gate)],
          child: MaterialApp.router(
            theme: AuraThemeV2.light,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            routerConfig: router,
          ),
        ),
      );
      await tester.pumpAndSettle();
      return router;
    }

    testWidgets('renders three pages and walks through them', (tester) async {
      await pump(tester, _Gate(failures: 0));
      final l10n = AppLocalizationsEn();
      expect(find.text(l10n.onboardingCopilotTitle), findsOneWidget);
      await tester.tap(find.text(l10n.onboardingNext));
      await tester.pumpAndSettle();
      expect(find.text(l10n.onboardingPrivacyTitle), findsOneWidget);
      await tester.tap(find.text(l10n.onboardingNext));
      await tester.pumpAndSettle();
      expect(find.text(l10n.onboardingTourTitle), findsOneWidget);
      expect(find.text(l10n.onboardingGetStarted), findsOneWidget);
    });

    // MOB-6: the tour names what the app actually has, says "this device" (the web and desktop
    // read it too), and the page dots tell a screen reader where you are.
    testWidgets('the copy matches the side menu, and the dots read "Page N of 3"', (tester) async {
      final semantics = tester.ensureSemantics();
      await pump(tester, _Gate(failures: 0));
      final l10n = AppLocalizationsEn();
      final dots = find.byKey(const Key('onboarding-page-dots'));
      expect(tester.getSemantics(dots), isSemantics(label: 'Page 1 of 3'));

      await tester.tap(find.text(l10n.onboardingNext));
      await tester.pumpAndSettle();
      expect(tester.getSemantics(dots), isSemantics(label: 'Page 2 of 3'));
      expect(l10n.onboardingPrivacyBody, contains('this device'));
      expect(l10n.onboardingPrivacyBody, isNot(contains('this phone')));
      // The privacy policy names the AI companies; the app must not say its own models do the reading.
      for (final text in [l10n.onboardingPrivacyBody, l10n.settingsAboutBody]) {
        expect(text, contains('Privacy Policy'));
        expect(text, isNot(contains('AURA runs itself')));
      }

      await tester.tap(find.text(l10n.onboardingNext));
      await tester.pumpAndSettle();
      expect(tester.getSemantics(dots), isSemantics(label: 'Page 3 of 3'));
      for (final label in [l10n.sideMenuChats, l10n.sideMenuCode, l10n.sideMenuTasks, l10n.settingsPageTitle]) {
        expect(l10n.onboardingTourTitle, contains(label));
      }
      for (final gone in ['Today', 'Life Hub', 'You']) {
        expect(l10n.onboardingTourTitle, isNot(contains(gone)));
        expect(l10n.onboardingTourBody, isNot(contains(gone)));
      }
      semantics.dispose();
    });

    testWidgets(
      'a failed finish says so, keeps the page, and Retry completes it',
      (tester) async {
        final gate = _Gate(failures: 1);
        await pump(tester, gate);
        final l10n = AppLocalizationsEn();

        await tester.tap(find.text(l10n.onboardingSkip));
        await tester.pumpAndSettle();
        expect(
          find.text(l10n.onboardingCopilotTitle),
          findsOneWidget,
          reason: 'must not navigate away on failure',
        );
        expect(find.textContaining('PlatformException'), findsNothing);
        expect(find.text('Retry'), findsOneWidget);

        await tester.tap(find.text('Retry'));
        await tester.pumpAndSettle();
        expect(gate.completed, isTrue);
        expect(find.text('landed'), findsOneWidget);
      },
    );
  });
}

class _EmptyHistory implements ApprovalsHistoryClient {
  @override
  Future<ApprovalsPageResult> page({
    String? status,
    String? cursor,
    int limit = 30,
  }) async => const ApprovalsPageResult(records: [], nextCursor: null);
}

/// Answers each `syncMemories` from [script]: an exception is thrown, a list is returned.
class _FakeMemory extends MemoryRepository {
  _FakeMemory(super.db, super.ref, this.script);
  final List<Object> script;
  int syncs = 0;

  @override
  Future<List<MemoryItem>> syncMemories({
    int limit = 100,
    int offset = 0,
    bool throwOnFailure = false,
  }) async {
    final step = script[syncs < script.length ? syncs : script.length - 1];
    syncs++;
    if (step is Exception) throw step;
    if (step is Future<List<MemoryItem>>) return step;
    return step as List<MemoryItem>;
  }

  @override
  Future<List<MemoryItem>> loadLocalMemories({
    int limit = 100,
    int offset = 0,
  }) async => const [];
}

class _Gate extends OnboardingGate {
  _Gate({required this.failures});
  int failures;
  bool completed = false;

  @override
  bool? build() => false;

  @override
  Future<void> complete() async {
    if (failures > 0) {
      failures--;
      throw Exception('PlatformException(Keystore error)');
    }
    completed = true;
    state = true;
  }
}
