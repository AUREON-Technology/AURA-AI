// The line above the message box once 80% of a plan's allowance is used (2026-12-28): what is left and
// when it comes back, shown once for each refill. Nothing shows for an older server.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/plan_notice.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/plan_notice_line.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final _tomorrow = DateTime.now().add(const Duration(days: 1));

TurnMeta _nearly({int used = 20, int allowed = 25, String limit = 'messages', String window = 'day', DateTime? resetsAt}) =>
    TurnMeta.fromJson({
      'plan_notice': {
        'limit': limit, 'window': window, 'used': used, 'allowed': allowed, 'left': allowed - used,
        'resets_at': (resetsAt ?? _tomorrow).toUtc().toIso8601String(),
      },
    });


void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AppDatabase db;
  late ProviderContainer container;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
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

  Finder line() => find.byKey(const ValueKey('chat-plan-notice'));

  test('the done frame\'s notice survives the round trip through the stored turn meta', () {
    final again = TurnMeta.decode(_nearly().encode()).planNotice!;
    expect((again.limit, again.window, again.left, again.percent), ('messages', 'day', 5, 80));
  });

  test('a notice the app does not understand is no notice', () {
    for (final bad in [null, 'x', {}, {'limit': 'storage', 'window': 'day', 'used': 1, 'allowed': 2},
      {'limit': 'messages', 'window': 'day', 'used': 1, 'allowed': 0, 'resets_at': '2026-12-21T00:00:00Z'},
      {'limit': 'messages', 'window': 'day', 'used': 1, 'allowed': 2}]) {
      expect(PlanNotice.tryParse(bad), isNull, reason: '$bad');
    }
  });

  testWidgets('says how many messages are left and when more come', (tester) async {
    await tester.runAsync(() => reply('m1', _nearly(resetsAt: DateTime(_tomorrow.year, _tomorrow.month, _tomorrow.day))));
    await pump(tester, const PlanNoticeLine(conversationId: 'c1'));
    expect(find.text('5 messages left today'), findsOneWidget);
    expect(find.textContaining('12:00'), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('is announced once a day, not under every reply, even after a restart', (tester) async {
    final now = DateTime.now();
    await tester.runAsync(() => reply('m1', _nearly(), at: now.subtract(const Duration(minutes: 5))));
    await pump(tester, const PlanNoticeLine(conversationId: 'c1'));
    expect(line(), findsOneWidget);
    await tester.runAsync(() => reply('m2', _nearly(used: 21), at: now.subtract(const Duration(minutes: 1))));
    await tester.pump(const Duration(milliseconds: 50));
    await tester.pump(const Duration(milliseconds: 50));
    expect(line(), findsNothing);
    final saved = (await SharedPreferences.getInstance()).getString(PlanNoticesShown.key);
    expect(saved, contains('m1'));
    await tearDownTree(tester);
  });

  testWidgets('a reply with plenty left, and a notice whose time has passed, show nothing', (tester) async {
    await tester.runAsync(() => reply('m1', _nearly(resetsAt: DateTime.now().subtract(const Duration(hours: 1)))));
    await pump(tester, const PlanNoticeLine(conversationId: 'c1'));
    expect(line(), findsNothing);
    await tester.runAsync(() => reply('m2', const TurnMeta(), at: DateTime.now().add(const Duration(seconds: 1))));
    await tester.pump(const Duration(milliseconds: 50));
    expect(line(), findsNothing);
    await tearDownTree(tester);
  });

  testWidgets('tokens are a share, and Arabic counts messages its own way', (tester) async {
    await tester.runAsync(() => reply('m1', _nearly(limit: 'tokens', used: 85000, allowed: 100000)));
    await pump(tester, const PlanNoticeLine(conversationId: 'c1'));
    expect(find.text("You've used 85% of today's tokens"), findsOneWidget);
    await tearDownTree(tester);
  });

  testWidgets('Arabic', (tester) async {
    await tester.runAsync(() => reply('m1', _nearly()));
    await pump(tester, const PlanNoticeLine(conversationId: 'c1'), locale: const Locale('ar'));
    expect(find.text('فاضلك 5 رسايل النهارده'), findsOneWidget);
    await tearDownTree(tester);
  });
}
