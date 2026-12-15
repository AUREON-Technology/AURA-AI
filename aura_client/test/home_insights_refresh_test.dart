// Pulling the Today page down asks for today's insights (POST /insights/generate) before it
// re-reads the list (GET /insights), instead of re-reading whatever the last scheduled run left.
// Before this, only an empty list ever triggered a generation, so a pull could not refresh.

import 'dart:async';

import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/insights/insights_client.dart';
import 'package:aura_client/features/calendar/data/calendar_repository.dart';
import 'package:aura_client/features/finance/data/finance_repository.dart';
import 'package:aura_client/features/health/data/health_repository.dart';
import 'package:aura_client/features/home/presentation/home_page.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/features/tasks/data/task_repository.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

class _OfflineRouter extends AuraAIRouter {
  _OfflineRouter(super.ref);

  @override
  Future<bool> probeGateway() async => false;
}

Widget _app(List<Override> overrides) => ProviderScope(
      overrides: overrides,
      child: const MaterialApp(
        localizationsDelegates: [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        supportedLocales: AppLocalizations.supportedLocales,
        home: HomePage(),
      ),
    );

List<Override> _overrides(MockClient httpClient) => [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      insightsClientProvider.overrideWith((ref) => InsightsClient(ref, httpClient: httpClient, timezone: () async => 'Asia/Riyadh')),
      tasksStreamProvider.overrideWith((ref) => Stream.value(const <Task>[])),
      calendarEventsStreamProvider.overrideWith((ref) => Stream.value(const <CalendarEvent>[])),
      financeTransactionsStreamProvider.overrideWith((ref) => Stream.value(const <FinanceRecord>[])),
      dailyHealthStreamProvider.overrideWith((ref, date) => Stream.value(null)),
      aiRouter.overrideWith((ref) => _OfflineRouter(ref)),
      notificationsProvider.overrideWith((ref) => Stream.value(const <AppNotification>[])),
      notificationsLastReadProvider.overrideWith((ref) async => null),
      serverInboxProvider.overrideWith((ref) async => ServerInbox.empty),
    ];

String _insightJson(String id, String message) =>
    '[{"id":"$id","kind":"overdue_tasks","message":"$message","explanation":"why","citations":[],'
    '"created_at":"2026-12-08T09:00:00Z"}]';

/// The Today page keeps a repeating animation alive, so `pumpAndSettle` never returns, and the
/// client's header lookup (token, attestation) needs real time that fake time does not give it:
/// real waits and short frames alternate until the fake HTTP client and the section entrances are done.
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 25)));
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// A tall window so the insights, which sit below the capture bar, are built without scrolling.
void _tallScreen(WidgetTester tester) {
  tester.view.physicalSize = const Size(800, 3000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('a pull regenerates insights, then re-reads the list', (tester) async {
    final recorded = <String>[];
    var generated = false;
    final httpClient = MockClient((request) async {
      recorded.add('${request.method} ${request.url.path}');
      if (request.url.path.endsWith('/generate')) {
        generated = true;
        return http.Response(_insightJson('i2', 'Fresh insight'), 200);
      }
      return http.Response(generated ? _insightJson('i2', 'Fresh insight') : _insightJson('i1', 'Stale insight'), 200);
    });

    _tallScreen(tester);
    await tester.pumpWidget(_app(_overrides(httpClient)));
    await _settle(tester);
    expect(find.text('Stale insight'), findsOneWidget);
    expect(recorded, ['GET /api/v3/insights'], reason: 'a non-empty list is not regenerated on open');

    unawaited(tester.state<RefreshIndicatorState>(find.byType(RefreshIndicator)).show());
    await _settle(tester);

    expect(recorded, ['GET /api/v3/insights', 'POST /api/v3/insights/generate', 'GET /api/v3/insights']);
    expect(find.text('Fresh insight'), findsOneWidget);
    expect(find.text('Stale insight'), findsNothing);
  });

  testWidgets('a failed regeneration keeps the insights already on screen', (tester) async {
    final recorded = <String>[];
    final httpClient = MockClient((request) async {
      recorded.add('${request.method} ${request.url.path}');
      if (request.url.path.endsWith('/generate')) return http.Response('{"error":"boom"}', 503);
      return http.Response(_insightJson('i1', 'Stale insight'), 200);
    });

    _tallScreen(tester);
    await tester.pumpWidget(_app(_overrides(httpClient)));
    await _settle(tester);
    unawaited(tester.state<RefreshIndicatorState>(find.byType(RefreshIndicator)).show());
    await _settle(tester);

    expect(recorded, contains('POST /api/v3/insights/generate'));
    expect(find.text('Stale insight'), findsOneWidget);
  });
}
