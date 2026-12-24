// The limit card and the backup notes (2026-12-24).
//
// When every provider that could answer is at its request limit, the server says so and when one is
// free again (`details.reason: limit_reached`, `retry_at`). The chat used to answer every such turn with
// "Cloud AI is currently unavailable" and a Retry that failed again; now it gives the time and wakes the
// button then. When a chat backup answers instead, the answer says what that changed.

import 'dart:async';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_limit_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/features/chat/presentation/widgets/turn_status_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final _en = AppLocalizationsEn();
final _ar = AppLocalizationsAr();

class _ScriptedSseClient extends SseAgentClient {
  _ScriptedSseClient(super.ref, this.script);

  final Stream<SseChatEvent> Function() script;

  @override
  Stream<SseChatEvent> streamAgentEvents({
    required String message,
    required String sessionId,
    required String agentId,
    bool useKnowledge = true,
    bool useMemory = true,
    bool useTools = true,
    List<String> approvalIds = const [],
    String? correlationId,
    int maxOutputTokens = 1024,
    double temperature = 0.3,
    List<ChatImageAttachment> images = const [],
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
  }) =>
      script();
}

Widget _app(Widget child, {Locale locale = const Locale('en')}) => MaterialApp(
      theme: AuraThemeV2.dark,
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('the row text', () {
    test('keeps the time and still reads as a connection error to an older app', () {
      final text = chatConnectionErrorText('all_providers_failed', {
        'reason': 'limit_reached',
        'retry_at': '2026-12-24T01:19:00+00:00',
      });
      expect(isChatLimitText(text), isTrue);
      expect(isChatConnectionErrorText(text), isTrue);
      expect(chatLimitRetryAt(text), DateTime.utc(2026, 12, 24, 1, 19));
    });

    test('without a usable time it is still the limit card', () {
      for (final at in [null, 'soon', 7]) {
        final text = chatConnectionErrorText('all_providers_failed', {'reason': 'limit_reached', 'retry_at': at});
        expect(isChatLimitText(text), isTrue);
        expect(chatLimitRetryAt(text), isNull);
      }
    });

    test('any other failure keeps its own row', () {
      expect(chatConnectionErrorText('http_503', {'attempts': const []}), 'Connection Error: http_503');
      expect(chatConnectionErrorText(null), kChatConnectionErrorMessage);
      expect(isChatLimitText(kChatConnectionErrorMessage), isFalse);
    });
  });

  group('the card', () {
    final now = DateTime(2026, 12, 24, 3, 5);

    testWidgets('gives the time, and its button wakes then', (tester) async {
      var clock = now;
      var retries = 0;
      await tester.pumpWidget(_app(ChatLimitCard(
        retryAt: DateTime(2026, 12, 24, 3, 19).toUtc(),
        canRetry: true,
        onRetry: () => retries++,
        onReport: () {},
        now: () => clock,
      )));
      expect(find.text(_en.chatLimitTitle), findsOneWidget);
      expect(find.text(_en.chatLimitBody('3:19 AM')), findsOneWidget);
      await tester.tap(find.text(_en.chatLimitTryAgainAt('3:19 AM')), warnIfMissed: false);
      expect(retries, 0, reason: 'it would only fail again');

      clock = DateTime(2026, 12, 24, 3, 19, 1);
      await tester.pump(const Duration(minutes: 5, seconds: 1));
      expect(find.text(_en.chatLimitBodyReady), findsOneWidget);
      await tester.tap(find.text(_en.retry));
      expect(retries, 1);
    });

    testWidgets('names the day when it is not today, and speaks Arabic', (tester) async {
      await tester.pumpWidget(_app(
        ChatLimitCard(
          retryAt: DateTime(2026, 12, 25, 2).toUtc(),
          canRetry: true,
          onRetry: () {},
          onReport: () {},
          now: () => now,
        ),
        locale: const Locale('ar'),
      ));
      expect(find.text(_ar.chatLimitTitle), findsOneWidget);
      expect(find.textContaining('25 '), findsNWidgets(2), reason: 'in the sentence and on the button');
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('offers no retry once a later message followed', (tester) async {
      await tester.pumpWidget(_app(ChatLimitCard(
        retryAt: null, canRetry: false, onRetry: () {}, onReport: () {}, now: () => now,
      )));
      expect(find.byKey(const Key('chat-limit-retry')), findsNothing);
      expect(find.text(_en.chatRetryOnlyLatestTurn), findsOneWidget);
    });
  });

  group('a turn', () {
    late AppDatabase db;

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
    });
    tearDown(() async => db.close());

    ProviderContainer session(Stream<SseChatEvent> Function() script) {
      final container = ProviderContainer(overrides: [
        databaseProvider.overrideWith((ref) => db),
        sseAgentClientProvider.overrideWith((ref) => _ScriptedSseClient(ref, script)),
      ]);
      addTearDown(container.dispose);
      return container;
    }

    Future<List<Message>> rows(String role) =>
        (db.select(db.messages)..where((m) => m.role.equals(role))).get();

    test('refused at the limit stores when to try again', () async {
      final c = session(() => Stream.value(SseChatEvent.fromWire('error', {
            'error': 'all_providers_failed',
            'message': 'no provider',
            'details': {'reason': 'limit_reached', 'retry_at': '2026-12-24T01:19:00+00:00'},
          })));
      final answered = await c.read(chatRepositoryProvider)
          .sendChatMessage(conversationId: 'conv-1', userContent: 'hello');
      expect(answered, isFalse);
      final row = (await rows('assistant')).single;
      expect(chatLimitRetryAt(row.content), DateTime.utc(2026, 12, 24, 1, 19));
    });

    test('retried is never on screen twice', () async {
      var failing = true;
      final c = session(() => failing
          ? Stream.value(SseChatEvent.fromWire('error', {'error': 'all_providers_failed'}))
          : Stream.fromIterable([
              SseChatEvent.fromWire('token', {'text': 'Hi.'}),
              SseChatEvent.fromWire('done', {'turn_id': 't'}),
            ]));
      final repo = c.read(chatRepositoryProvider);
      await repo.sendChatMessage(conversationId: 'conv-1', userContent: 'hello');
      failing = false;

      final seen = <int>[];
      final watch = (db.select(db.messages)..where((m) => m.role.equals('user')))
          .watch()
          .listen((rows) => seen.add(rows.length));
      await pumpEventQueue();
      final failed = (await rows('assistant')).single;
      expect(await repo.retryLastFailedTurn(conversationId: 'conv-1', errorMessageId: failed.id), isTrue);
      await pumpEventQueue();
      await watch.cancel();
      expect(seen, everyElement(1));
      expect((await rows('assistant')).single.content, 'Hi.');
    });

    testWidgets('waiting for the small model says why it is slow', (tester) async {
      final hold = StreamController<SseChatEvent>();
      final c = session(() => hold.stream);
      late Future<bool> sending;
      late Message row;
      await tester.runAsync(() async {
        sending = c.read(chatRepositoryProvider)
            .sendChatMessage(conversationId: 'conv-1', userContent: 'hello');
        hold.add(SseChatEvent.fromWire('backup', {'role': 'small'}));
        do {
          await Future<void>.delayed(const Duration(milliseconds: 5));
          final all = await rows('assistant');
          if (all.isEmpty) continue;
          row = all.single;
          if (TurnMeta.decode(row.turnMetaJson).smallBackup) break;
        } while (true);
      });
      await tester.pumpWidget(UncontrolledProviderScope(
        container: c,
        child: _app(MessageBubble(message: row, isUser: false)),
      ));
      await tester.pump();
      expect(find.text(_en.chatSmallBackupAnswering), findsOneWidget);

      await tester.runAsync(() async {
        hold
          ..add(SseChatEvent.fromWire('token', {'text': 'Hi.'}))
          ..add(SseChatEvent.fromWire('done', {'turn_id': 't', 'degraded': true, 'degraded_reasons': ['chat_backup_small']}));
        await hold.close();
        await sending;
        row = (await rows('assistant')).single;
      });
      expect(TurnMeta.decode(row.turnMetaJson).smallBackup, isFalse);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('after a backup answered', () {
    TurnMeta meta(List<String> reasons) => TurnMeta(degraded: true, degradedReasons: reasons);

    test('the note says private content was left out only when it was', () {
      expect(TurnStatusRow.degradedNote(_en, ['chat_backup', 'private_context_skipped']),
          _en.chatTurnBackupWithoutPrivateContext);
      expect(TurnStatusRow.degradedNote(_en, ['private_context_skipped']), _en.chatTurnPrivateContextSkipped);
      expect(TurnStatusRow.degradedNote(_en, ['chat_backup']), isNull);
    });

    test('"About this answer" names the backup once, however it was reached', () {
      for (final reasons in [
        ['chat_backup'],
        ['chat_backup_small'],
        ['provider_fallback', 'chat_backup'],
      ]) {
        expect(TurnStatusRow.aboutLines(_en, meta(reasons)).map((l) => l.short), [_en.chatAboutBackupShort]);
      }
    });
  });
}
