import 'package:aura_client/desktop/agent/chat_history.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

EngineerSession _s(String id, String? title, DateTime at) =>
    EngineerSession(id: id, title: title, status: EngineerSessionStatus.done, updatedAt: at);

void main() {
  final now = DateTime(2026, 12, 6, 15);

  test('buckets by calendar day, newest first, empty buckets left out', () {
    final g = groupChatHistory([
      _s('old', 'Old', DateTime(2026, 12, 1, 9)),
      _s('t1', 'Early today', DateTime(2026, 12, 6, 0, 5)),
      _s('y', 'Late yesterday', DateTime(2026, 12, 5, 23, 59)),
      _s('t2', 'Later today', DateTime(2026, 12, 6, 14)),
    ], now: now);
    expect(g.keys, [ChatHistoryGroup.today, ChatHistoryGroup.yesterday, ChatHistoryGroup.earlier]);
    expect(g[ChatHistoryGroup.today]!.map((s) => s.id), ['t2', 't1']);
    expect(g[ChatHistoryGroup.yesterday]!.map((s) => s.id), ['y']);
    expect(g[ChatHistoryGroup.earlier]!.map((s) => s.id), ['old']);
    expect(groupChatHistory([_s('o', 'x', DateTime(2026, 1, 1))], now: now).keys, [ChatHistoryGroup.earlier]);
  });

  test('search ignores case, trims, and drops untitled chats', () {
    final all = [
      _s('a', 'Fix Login bug', DateTime(2026, 12, 6, 10)),
      _s('b', 'Write docs', DateTime(2026, 12, 6, 11)),
      _s('c', null, DateTime(2026, 12, 6, 12)),
    ];
    final hit = groupChatHistory(all, now: now, query: '  login ');
    expect(hit[ChatHistoryGroup.today]!.map((s) => s.id), ['a']);
    expect(groupChatHistory(all, now: now, query: 'zzz'), isEmpty);
    expect(groupChatHistory(all, now: now, query: '  ')[ChatHistoryGroup.today], hasLength(3));
  });

  testWidgets('history dialog shows day headings and search narrows the list', (tester) async {
    final at = DateTime.now();
    final sessions = [
      _s('a', 'Fix login bug', at),
      _s('b', 'Write docs', at.subtract(const Duration(days: 30))),
    ];
    await tester.pumpWidget(ProviderScope(
      overrides: [
        engineerSessionsProvider.overrideWith((ref) => AsyncData(sessions)),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(body: ChatHistoryButton()),
      ),
    ));
    await tester.tap(find.byKey(const Key('chat-history-button')));
    await tester.pumpAndSettle();
    expect(find.text('Today'), findsOneWidget);
    expect(find.text('Earlier'), findsOneWidget);
    expect(find.text('Fix login bug'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('chat-history-search')), 'docs');
    await tester.pump();
    expect(find.text('Fix login bug'), findsNothing);
    expect(find.text('Write docs'), findsOneWidget);
    expect(find.text('Today'), findsNothing);

    await tester.enterText(find.byKey(const Key('chat-history-search')), 'nothing');
    await tester.pump();
    expect(find.text('No chat matches your search'), findsOneWidget);
  });
}
