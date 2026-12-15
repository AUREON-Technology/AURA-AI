// One conversation's server-side record (`GET|POST /sessions/{id}/checkpoint`,
// `GET /sessions/{id}/export`): the client's reading of each answer and refusal, the checkpoint
// and export sheets, and their entries in the conversation menu.
//
// Contract from aura_core/api/v3.py (`get_session_checkpoint`, `write_session_checkpoint`) and
// aura_core/api/export.py (`export_session`): the checkpoint comes back as
// `{session_id, checkpoint: {decisions, completed, blockers, next_steps, source, covers_messages,
// created_at (epoch seconds)}}`; 404 for a conversation with none saved (GET) or nothing held on
// the server (POST, `reason: empty_session`); the markdown export names its file in
// Content-Disposition and the JSON export does not; both answer 404 when the server holds no
// transcript and 429 when exporting too often.
import 'dart:convert';
import 'dart:typed_data';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart' show saveDownloadProvider;
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/session_client.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_sidebar.dart';
import 'package:aura_client/features/chat/presentation/widgets/conversation_session_sheets.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

Map<String, dynamic> _checkpointJson({String source = 'model'}) => {
      'session_id': 'conv-1',
      'checkpoint': {
        'decisions': ['Use Postgres'],
        'completed': ['Schema drafted'],
        'blockers': <String>[],
        'next_steps': ['Write the migration', 'Run the suite'],
        'source': source,
        'covers_messages': 12,
        'created_at': 1796000000.0,
      },
    };

/// A [SessionClient] that answers from memory, for the sheets.
class _FakeSession implements SessionClient {
  SessionCheckpoint? saved;
  Object? readError;
  Object? writeError;
  Object? exportError;
  int writes = 0;
  final exports = <ConversationExportFormat>[];

  @override
  Future<SessionCheckpoint?> checkpoint(String sessionId) async {
    if (readError != null) throw readError!;
    return saved;
  }

  @override
  Future<SessionCheckpoint> writeCheckpoint(String sessionId) async {
    writes++;
    if (writeError != null) throw writeError!;
    return saved = SessionCheckpoint.fromJson(
        (_checkpointJson()['checkpoint'] as Map<String, dynamic>));
  }

  @override
  Future<({String fileName, Uint8List bytes})> exportConversation(
    String sessionId, {
    required ConversationExportFormat format,
  }) async {
    exports.add(format);
    if (exportError != null) throw exportError!;
    final markdown = format == ConversationExportFormat.markdown;
    return (
      fileName: markdown ? 'aura-chat-conv-1.md' : 'aura-chat-conv-1.json',
      bytes: Uint8List.fromList(utf8.encode(markdown ? '# Chat' : '{}')),
    );
  }
}

AuraApiError _status(int code, {String error = 'not_found'}) =>
    AuraApiError(error: error, message: error, retryable: code == 429, statusCode: code);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));

  group('SessionClient', () {
    late List<http.Request> seen;

    SessionClient clientAnswering(http.Response Function(http.Request) answer) {
      seen = [];
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: MockClient((request) async {
              seen.add(request);
              return answer(request);
            }))),
      ]);
      addTearDown(container.dispose);
      return container.read(sessionClientProvider);
    }

    test('reads a saved checkpoint, with its lists, source and time', () async {
      final client = clientAnswering((_) => http.Response(jsonEncode(_checkpointJson()), 200));
      final checkpoint = (await client.checkpoint('conv-1'))!;

      expect(seen.single.method, 'GET');
      expect(seen.single.url.path, '/api/v3/sessions/conv-1/checkpoint');
      expect(checkpoint.decisions, ['Use Postgres']);
      expect(checkpoint.nextSteps, ['Write the migration', 'Run the suite']);
      expect(checkpoint.blockers, isEmpty);
      expect(checkpoint.source, 'model');
      expect(checkpoint.coversMessages, 12);
      expect(checkpoint.createdAt!.toUtc().millisecondsSinceEpoch, 1796000000 * 1000);
    });

    test('a conversation with no checkpoint is null, not an error; other failures still are', () async {
      var status = 404;
      final client = clientAnswering((_) => http.Response('{"detail":{"error":"not_found"}}', status));
      expect(await client.checkpoint('conv-1'), isNull);

      status = 503;
      await expectLater(client.checkpoint('conv-1'), throwsA(isA<AuraApiError>()));
    });

    test('writing posts to the checkpoint route and returns what was written', () async {
      final client = clientAnswering((_) => http.Response(jsonEncode(_checkpointJson(source: 'extractive')), 200));
      final written = await client.writeCheckpoint('conv-1');

      expect(seen.single.method, 'POST');
      expect(seen.single.url.path, '/api/v3/sessions/conv-1/checkpoint');
      expect(seen.single.headers.containsKey('Idempotency-Key'), isTrue, reason: 'the route takes one');
      expect(written.source, 'extractive');
    });

    test('writing for a conversation the server holds nothing of is a 404 the caller can read', () async {
      final client = clientAnswering(
          (_) => http.Response('{"detail":{"error":"not_found","reason":"empty_session"}}', 404));
      await expectLater(
        client.writeCheckpoint('conv-1'),
        throwsA(isA<AuraApiError>().having((e) => e.statusCode, 'statusCode', 404)),
      );
    });

    test('a session id with unsafe characters is encoded into the path', () async {
      final client = clientAnswering((_) => http.Response(jsonEncode(_checkpointJson()), 200));
      await client.checkpoint('a/b c');
      expect(seen.single.url.path, '/api/v3/sessions/a%2Fb%20c/checkpoint');
    });

    test('markdown export asks for markdown and uses the file name the server gives', () async {
      final client = clientAnswering((_) => http.Response.bytes(
            utf8.encode('# Chat\n\nمرحبا'),
            200,
            headers: {
              'content-type': 'text/markdown; charset=utf-8',
              'content-disposition': 'attachment; filename="aura-chat-conv-1.md"',
            },
          ));
      final file = await client.exportConversation('conv-1', format: ConversationExportFormat.markdown);

      expect(seen.single.url.path, '/api/v3/sessions/conv-1/export');
      expect(seen.single.url.queryParameters['format'], 'markdown');
      expect(file.fileName, 'aura-chat-conv-1.md');
      expect(utf8.decode(file.bytes), contains('مرحبا'), reason: 'the bytes are kept as they came, not re-decoded');
    });

    test('JSON export has no Content-Disposition, so the name is made here', () async {
      final client = clientAnswering((_) => http.Response('{"version":1,"messages":[]}', 200));
      final file = await client.exportConversation('conv_9f/../x', format: ConversationExportFormat.json);

      expect(seen.single.url.queryParameters['format'], 'json');
      expect(file.fileName, 'aura-chat-conv_9f_.._x.json');
      expect(file.fileName.contains('/'), isFalse);
      expect(jsonDecode(utf8.decode(file.bytes)), containsPair('version', 1));
    });

    test('export refusals keep their status: 404 for no transcript, 429 for too many', () async {
      var status = 404;
      final client = clientAnswering((_) => http.Response('{"error":"not_found","message":"none"}', status));
      await expectLater(
        client.exportConversation('conv-1', format: ConversationExportFormat.json),
        throwsA(isA<AuraApiError>().having((e) => e.statusCode, 'statusCode', 404)),
      );
      status = 429;
      await expectLater(
        client.exportConversation('conv-1', format: ConversationExportFormat.json),
        throwsA(isA<AuraApiError>().having((e) => e.statusCode, 'statusCode', 429)),
      );
    });
  });

  group('sheets', () {
    late _FakeSession session;
    late AppDatabase db;
    late List<({String fileName, Uint8List bytes})> saved;
    late bool saveAnswers;

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
      session = _FakeSession();
      saved = [];
      saveAnswers = true;
    });

    tearDown(() => db.close());

    Future<void> pump(WidgetTester tester, Widget child) async {
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          databaseProvider.overrideWith((ref) => db),
          sessionClientProvider.overrideWithValue(session),
          saveDownloadProvider.overrideWithValue(({required fileName, required bytes, dialogTitle}) async {
            saved.add((fileName: fileName, bytes: bytes));
            return saveAnswers;
          }),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.light,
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

    testWidgets('checkpoint sheet with none saved offers Save, and shows what was written', (tester) async {
      await pump(tester, const ConversationCheckpointSheet(conversationId: 'conv-1'));
      expect(find.byKey(const Key('chat-checkpoint-none')), findsOneWidget);
      expect(find.text(en.chatCheckpointSave), findsOneWidget);

      await tester.tap(find.byKey(const Key('chat-checkpoint-save')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      expect(session.writes, 1);
      expect(find.byKey(const Key('chat-checkpoint-none')), findsNothing);
      expect(find.text('Use Postgres'), findsOneWidget);
      expect(find.text('Write the migration'), findsOneWidget);
      expect(find.text(en.chatCheckpointNothingListed), findsOneWidget, reason: 'the empty blockers list says so');
      expect(find.text(en.chatCheckpointSourceModel), findsOneWidget);
      expect(find.text(en.chatCheckpointUpdate), findsOneWidget, reason: 'now it updates, not first-saves');
      await tearDownTree(tester);
    });

    testWidgets('checkpoint sheet shows an existing checkpoint straight away', (tester) async {
      session.saved = SessionCheckpoint.fromJson(_checkpointJson(source: 'extractive')['checkpoint'] as Map<String, dynamic>);
      await pump(tester, const ConversationCheckpointSheet(conversationId: 'conv-1'));
      expect(find.text('Schema drafted'), findsOneWidget);
      expect(find.text(en.chatCheckpointSourceExtractive), findsOneWidget);
      expect(find.textContaining('Covers 12 messages'), findsOneWidget);
      await tearDownTree(tester);
    });

    testWidgets('writing for a conversation the server holds nothing of says so, in words', (tester) async {
      session.writeError = _status(404);
      await pump(tester, const ConversationCheckpointSheet(conversationId: 'conv-1'));
      await tester.tap(find.byKey(const Key('chat-checkpoint-save')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      expect(find.text(en.chatCheckpointEmptySession), findsOneWidget);
      expect(find.byKey(const Key('chat-checkpoint-none')), findsOneWidget);
      await tearDownTree(tester);
    });

    testWidgets('export saves the chosen format under the name the server gave', (tester) async {
      await pump(tester, const ConversationExportSheet(conversationId: 'conv-1'));
      expect(find.text(en.chatExportPartialNote), findsOneWidget, reason: 'it says the export is partial');

      await tester.tap(find.byKey(const Key('chat-export-markdown')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(session.exports, [ConversationExportFormat.markdown]);
      expect(saved.single.fileName, 'aura-chat-conv-1.md');
      expect(utf8.decode(saved.single.bytes), '# Chat');
      await tearDownTree(tester);
    });

    testWidgets('JSON export works the same way', (tester) async {
      await pump(tester, const ConversationExportSheet(conversationId: 'conv-1'));
      await tester.tap(find.byKey(const Key('chat-export-json')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(session.exports, [ConversationExportFormat.json]);
      expect(saved.single.fileName, 'aura-chat-conv-1.json');
      await tearDownTree(tester);
    });

    testWidgets('a conversation with no server transcript gets a plain message, and can try again', (tester) async {
      session.exportError = _status(404);
      await pump(tester, const ConversationExportSheet(conversationId: 'conv-1'));
      await tester.tap(find.byKey(const Key('chat-export-json')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      expect(find.text(en.chatExportNothing), findsOneWidget);
      expect(saved, isEmpty);
      // The buttons are usable again: a second tap goes out.
      await tester.tap(find.byKey(const Key('chat-export-json')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(session.exports, hasLength(2));
      await tearDownTree(tester);
    });

    testWidgets('too many exports says to wait a minute', (tester) async {
      session.exportError = _status(429, error: 'rate_limited');
      await pump(tester, const ConversationExportSheet(conversationId: 'conv-1'));
      await tester.tap(find.byKey(const Key('chat-export-markdown')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(find.text(en.chatExportTooSoon), findsOneWidget);
      await tearDownTree(tester);
    });

    testWidgets('dismissing the save dialog is not an error and not a confirmation', (tester) async {
      saveAnswers = false;
      await pump(tester, const ConversationExportSheet(conversationId: 'conv-1'));
      await tester.tap(find.byKey(const Key('chat-export-markdown')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));
      expect(saved, hasLength(1));
      expect(find.textContaining('Saved aura-chat'), findsNothing);
      expect(find.byType(SnackBar), findsNothing);
      await tearDownTree(tester);
    });

    testWidgets("the conversation's menu offers Checkpoint and Export, and each opens its sheet", (tester) async {
      await db.into(db.messages).insert(MessagesCompanion.insert(
            id: 'u1',
            conversationId: 'conv-1',
            role: 'user',
            content: 'Plan the release',
            createdAt: DateTime(2026, 12, 1, 12),
          ));
      await pump(
        tester,
        Consumer(
          builder: (context, ref, _) => ChatSidebar(
            activeSessionId: ref.watch(activeConversationIdProvider),
            sessionsAsync: ref.watch(conversationsStreamProvider),
            isMobile: false,
          ),
        ),
      );

      await tester.tap(find.byKey(const ValueKey('chat-actions-conv-1')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('chat-rename')), findsOneWidget, reason: 'the existing entries stay');
      await tester.tap(find.byKey(const ValueKey('chat-checkpoint')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatCheckpointTitle), findsOneWidget);
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const ValueKey('chat-actions-conv-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('chat-export')));
      await tester.pumpAndSettle();
      expect(find.text(en.chatExportPartialNote), findsOneWidget);
      await tearDownTree(tester);
    });
  });
}
