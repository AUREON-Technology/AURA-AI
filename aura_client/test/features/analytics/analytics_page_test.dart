// MOB-7: "Usage on this device" reads in light and dark (palette colours, not the dark-only
// white-on-navy ones), its charts size to the width they have, and a failed read offers Retry.

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/analytics/presentation/analytics_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

TelemetryLog _log(String id, String type, double ms, {String model = 'server-sse'}) => TelemetryLog(
      id: id,
      eventType: type,
      latencyMs: ms,
      agentUsed: 'orchestrator',
      modelUsed: model,
      isOffline: false,
      createdAt: DateTime(2026, 12, 1),
    );

final _logs = [
  _log('1', 'request', 420),
  _log('2', 'request', 380),
  _log('3', 'failover', 0, model: 'failover'),
  _log('4', 'error', 0),
];

Future<void> _pump(
  WidgetTester tester, {
  required Future<List<TelemetryLog>> Function() read,
  ThemeData? theme,
  double width = 360,
}) async {
  tester.view
    ..physicalSize = Size(width, 1600)
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(ProviderScope(
    retry: (_, _) => null,
    overrides: [
      telemetryLogsFutureProvider.overrideWith((ref) => read()),
      accountUsageProvider.overrideWith((ref) async => const AccountUsage(metered: false, period: 'month')),
    ],
    child: MaterialApp(
      theme: theme ?? AuraThemeV2.light,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: const AnalyticsPage(),
    ),
  ));
  await tester.pumpAndSettle();
}

void main() {
  for (final (name, makeTheme) in [('light', () => AuraThemeV2.light), ('dark', () => AuraThemeV2.dark)]) {
    testWidgets('in $name the text is readable on the page and the charts lay out at phone width', (tester) async {
      await _pump(tester, read: () async => _logs, theme: makeTheme());
      expect(tester.takeException(), isNull);
      final context = tester.element(find.byType(AnalyticsPage));
      final palette = AuraPalette.of(context);
      for (final label in [_en.analyticsTotalRequests, _en.analyticsLatencyHistory]) {
        await tester.scrollUntilVisible(find.text(label), 200);
        final color = tester.widget<Text>(find.text(label)).style!.color!;
        expect(contrastRatio(color, palette.surface), greaterThanOrEqualTo(4.5), reason: '$label in $name');
      }
    });

    testWidgets('in $name the empty state is in the theme\'s colours, not white on navy', (tester) async {
      await _pump(tester, read: () async => const <TelemetryLog>[], theme: makeTheme());
      expect(find.byKey(const Key('analytics-empty')), findsOneWidget);
      final palette = AuraPalette.of(tester.element(find.byType(AnalyticsPage)));
      final message = tester.widget<Text>(find.text(_en.analyticsEmptyMessage));
      final color = message.style?.color ?? DefaultTextStyle.of(tester.element(find.text(_en.analyticsEmptyMessage))).style.color!;
      expect(contrastRatio(color, palette.background), greaterThanOrEqualTo(4.5));
    });
  }

  testWidgets('a chart takes its height from the width it has', (tester) async {
    await _pump(tester, read: () async => _logs, width: 360);
    final chart = find.byKey(const Key('analytics-latency-chart'));
    await tester.scrollUntilVisible(chart, 200);
    final narrow = tester.getSize(chart);
    expect(narrow.height, analyticsChartHeight(narrow.width));

    await _pump(tester, read: () async => _logs, width: 640);
    await tester.scrollUntilVisible(chart, 200);
    final wider = tester.getSize(chart);
    expect(wider.height, analyticsChartHeight(wider.width));
    expect(wider.height, greaterThan(narrow.height));
    expect(tester.takeException(), isNull);
  });

  testWidgets('two columns on a wide window, without overflow', (tester) async {
    await _pump(tester, read: () async => _logs, width: 1200);
    expect(tester.takeException(), isNull);
    expect(find.text(_en.analyticsLatestLogs), findsOneWidget);
  });

  test('chart height stays within readable limits', () {
    expect(analyticsChartHeight(100), 140);
    expect(analyticsChartHeight(400), 200);
    expect(analyticsChartHeight(2000), 260);
  });

  testWidgets('a failed read says so without the exception text, and Retry reads again', (tester) async {
    var reads = 0;
    await _pump(tester, read: () async {
      reads++;
      if (reads == 1) throw Exception('SqliteException: database is locked');
      return _logs;
    });
    expect(find.textContaining('SqliteException'), findsNothing);
    final retry = find.text(_en.retry);
    expect(retry, findsOneWidget);
    await tester.tap(retry);
    await tester.pumpAndSettle();
    expect(reads, 2);
    expect(find.text(_en.analyticsTotalRequests), findsOneWidget);
  });
}
