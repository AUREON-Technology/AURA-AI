// The chat's context meter (2026-12-20): a ring in the top bar, a breakdown sheet, and a warning above
// the message box once the last reply's context is 80% full. Nothing shows for an older server.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/context_snapshot.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/context_meter.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _frame = {
  'used': 23500,
  'budget': 28000,
  'window': 32768,
  'reply_reserve': 4096,
  'percent': 84,
  'parts': {
    'instructions': 1400,
    'files': 6800,
    'knowledge': 3100,
    'memory': 0,
    'tools': 2200,
    'conversation': 9200,
    'summary': 800,
  },
  'history': {'kept': 9, 'summarized': true, 'left_out': 0},
  'provider': 'hosted1',
  'model': 'qwen2.5-32b',
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AppDatabase db;
  late ProviderContainer container;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(overrides: [databaseProvider.overrideWith((ref) => db)]);
  });

  tearDown(() async {
    container.dispose();
    await db.close();
  });

  Future<void> reply(String id, TurnMeta meta, {DateTime? at}) => db.into(db.messages).insert(
        MessagesCompanion.insert(
          id: id,
          conversationId: 'c1',
          role: 'assistant',
          content: 'ok',
          turnMetaJson: Value(meta.encode()),
          createdAt: at ?? DateTime.now(),
        ),
      );

  Future<void> pump(WidgetTester tester, Widget child, {Locale locale = const Locale('en')}) async {
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: child),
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

  test('the done frame\'s context survives the round trip through the stored turn meta', () {
    final meta = TurnMeta.fromJson({'context': _frame});
    final again = TurnMeta.decode(meta.encode()).contextSnapshot!;
    expect(again.used, 23500);
    expect(again.budget, 28000);
    expect(again.percent, 84);
    expect(again.parts['files'], 6800);
    expect(again.keptMessages, 9);
    expect(again.summarized, isTrue);
    expect(again.model, 'qwen2.5-32b');
    expect(TurnMeta.fromJson(const {}).contextSnapshot, isNull);
    expect(ContextSnapshot.tryParse({'used': 1, 'budget': 0}), isNull);
  });

  test('token counts read at a glance and the draft estimate is about four characters a token', () {
    expect(formatTokens(812), '812');
    expect(formatTokens(26200), '26.2k');
    expect(formatTokens(32000), '32k');
    expect(formatTokens(128000), '128k');
    expect(estimateTokens(''), 0);
    expect(estimateTokens('abcdefgh'), 2);
  });

  test('the newest reply that reported a context wins', () {
    Message m(String id, Map<String, dynamic>? context, int minute) => Message(
          id: id,
          conversationId: 'c1',
          role: 'assistant',
          content: '',
          turnMetaJson: TurnMeta.fromJson({'context': ?context}).encode(),
          createdAt: DateTime(2026, 12, 20, 14, minute),
        );
    final picked = latestContextSnapshot([
      m('a', {..._frame, 'used': 1000}, 1),
      m('b', {..._frame, 'used': 2000}, 3),
      m('c', null, 5),
    ]);
    expect(picked!.used, 2000);
  });

  testWidgets('no meter and no warning before a reply reports its context', (tester) async {
    await reply('a1', const TurnMeta());
    await pump(tester, Column(children: [
      const ContextMeterButton(conversationId: 'c1'),
      ContextMeterWarning(conversationId: 'c1', controller: TextEditingController()),
    ]));
    expect(find.byKey(const ValueKey('chat-context-meter')), findsNothing);
    expect(find.byKey(const ValueKey('chat-context-warning')), findsNothing);
    await tearDownTree(tester);
  });

  testWidgets('the ring shows the percent and opens the breakdown', (tester) async {
    await reply('a1', TurnMeta.fromJson({'context': _frame}));
    await pump(tester, const Align(alignment: Alignment.topRight, child: ContextMeterButton(conversationId: 'c1')));
    expect(find.text('84%'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chat-context-meter')));
    await tester.pumpAndSettle();
    expect(find.text('Context window'), findsOneWidget);
    expect(find.text('23.5k of 28k tokens used · 84%'), findsOneWidget);
    expect(find.text('Files in this chat'), findsOneWidget);
    expect(find.text('6.8k'), findsOneWidget);
    // A part with nothing in it is left out.
    expect(find.text('Memory'), findsNothing);
    expect(
      tester.widget<Text>(find.byKey(const ValueKey('chat-context-history'))).data,
      'The last 9 messages are in full. Earlier ones are in a summary. '
      'The model has a 32.8k window, and 4.1k stays free for the reply.',
    );
    expect(find.byKey(const ValueKey('chat-context-new-chat')), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('from 80% a warning says what the draft adds', (tester) async {
    await reply('a1', TurnMeta.fromJson({'context': _frame}));
    final draft = TextEditingController();
    await pump(tester, ContextMeterWarning(conversationId: 'c1', controller: draft));
    expect(find.text("This chat's context is 84% full"), findsOneWidget);
    expect(find.textContaining('Your draft adds'), findsNothing);
    draft.text = 'x' * 4000;
    await tester.pump();
    expect(find.textContaining('Your draft adds about 1k tokens.'), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('below 80% there is no warning', (tester) async {
    await reply('a1', TurnMeta.fromJson({'context': {..._frame, 'used': 14000}}));
    await pump(tester, ContextMeterWarning(conversationId: 'c1', controller: TextEditingController()));
    expect(find.byKey(const ValueKey('chat-context-warning')), findsNothing);
    await tearDownTree(tester);
  });

  testWidgets('the sheet reads right to left in Arabic', (tester) async {
    await reply('a1', TurnMeta.fromJson({'context': _frame}));
    await pump(tester, const ContextMeterSheet(conversationId: 'c1'), locale: const Locale('ar'));
    expect(find.text('نافذة السياق'), findsOneWidget);
    expect(Directionality.of(tester.element(find.text('نافذة السياق'))), TextDirection.rtl);
    await tearDownTree(tester);
  });
}
