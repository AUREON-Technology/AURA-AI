import 'package:aura_client/core/insights/insights_client.dart';
import 'package:aura_client/features/home/presentation/insights_refresh_button.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeInsights implements InsightsClient {
  int generated = 0;
  int fetched = 0;

  @override
  Future<List<AppInsight>> generate() async {
    generated++;
    return const [];
  }

  @override
  Future<List<AppInsight>> fetch() async {
    fetched++;
    // Non-empty, so `insightsProvider`'s own first-load fallback (generate when the stored list is
    // empty) stays out of the count. With an empty list a refresh costs one extra, idempotent POST.
    return [
      AppInsight(id: 'i1', kind: 'k', message: 'm', explanation: 'e', createdAt: DateTime(2026, 12, 8)),
    ];
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  testWidgets('the refresh button asks the server to generate, then reads the list again', (tester) async {
    final fake = _FakeInsights();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [insightsClientProvider.overrideWithValue(fake)],
        child: MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Consumer(builder: (context, ref, _) {
              ref.watch(insightsProvider);
              return const InsightsRefreshButton();
            }),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(fake.fetched, 1);
    expect(fake.generated, 0);

    await tester.tap(find.byKey(const Key('insights-refresh')));
    await tester.pumpAndSettle();

    expect(fake.generated, 1, reason: 'a tap calls POST /insights/generate');
    expect(fake.fetched, 2, reason: 'and the list is read again afterwards');
    expect(find.byKey(const Key('insights-refresh')), findsOneWidget, reason: 'back to idle');
    expect(find.byTooltip('Refresh insights'), findsOneWidget);
  });
}
