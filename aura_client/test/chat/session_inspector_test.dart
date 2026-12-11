// The session details panel (UX Priority 1): it shows only what the server reported about the
// newest reply on this device, says so, and says plainly when there is nothing to show.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/session_inspector.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _NoneHeld implements ServerApprovalsClient {
  @override
  Future<List<ServerApproval>> pending() async => const [];
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));
  late AppDatabase db;
  late ProviderContainer container;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      serverApprovalsClientProvider.overrideWithValue(_NoneHeld()),
    ]);
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<void> reply(String content, TurnMeta meta) => db.into(db.messages).insert(
        MessagesCompanion.insert(
          id: 'a1',
          conversationId: 'c1',
          role: 'assistant',
          content: content,
          agentId: const Value('research_agent'),
          turnMetaJson: Value(meta.encode()),
          createdAt: DateTime.now(),
        ),
      );

  Future<void> pump(WidgetTester tester) async {
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(body: SessionInspector(conversationId: 'c1')),
      ),
    ));
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }
  }

  Future<void> tearDownTree(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  }

  String factValue(WidgetTester tester, String label) =>
      tester.widget<AuraInspectorFact>(find.widgetWithText(AuraInspectorFact, label)).value;

  testWidgets('shows the usage and steps the server reported for the last reply', (tester) async {
    await reply(
      'Here is what I found.',
      const TurnMeta(
        usage: {'prompt_tokens': 1200, 'completion_tokens': 340, 'total_tokens': 1540, 'cost_usd': 0.0021},
        steps: [TurnStep(stepId: 's1', kind: 'tool', status: 'succeeded', label: 'search_knowledge')],
      ),
    );
    await pump(tester);

    expect(find.byKey(const ValueKey('session-inspector-status')), findsOneWidget);
    expect(find.text(en.chatStatusCompleted), findsOneWidget);
    expect(factValue(tester, en.chatInspectorPromptTokens), '1200');
    expect(factValue(tester, en.chatInspectorCompletionTokens), '340');
    expect(factValue(tester, en.chatInspectorTotalTokens), '1540');
    expect(factValue(tester, en.chatInspectorCost), en.usageCostValue('0.0021'));
    expect(find.text('search_knowledge'), findsOneWidget);
    // Where the numbers come from is said, since another device's replies carry none.
    expect(find.text(en.chatInspectorDeviceNote), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('a reply without usage says so instead of showing zeros', (tester) async {
    await reply('Done.', const TurnMeta());
    await pump(tester);
    expect(find.byKey(const ValueKey('session-inspector-no-usage')), findsOneWidget);
    expect(find.byType(AuraInspectorFact).evaluate().where((e) {
      final label = (e.widget as AuraInspectorFact).label;
      return label == en.chatInspectorPromptTokens || label == en.chatInspectorCost;
    }), isEmpty);
    expect(find.text(en.chatInspectorNoSteps), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('a chat with no reply says it has none', (tester) async {
    await pump(tester);
    expect(find.text(en.chatInspectorNoReply), findsOneWidget);
    expect(find.text(en.chatInspectorUsage), findsNothing);
    await tearDownTree(tester);
  });
}
