// A turn in a folder on the person's computer is held by the server (ADR-072), so approved work goes on
// when the phone loses its connection. Report of 2026-12-30: an approval was accepted, the phone's
// connection dropped after 18 seconds, the commands were cancelled with it, and Try again asked for the
// same commands a second time.
import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:drift/drift.dart' hide isNotNull, isNull;
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _call = PendingToolCall(
  callId: 'step_s1', tool: 'run_command', arguments: {'command': 'ls'}, approvalId: 'apr.t1.n1', turnId: 'turn-1');

/// The gateway: `/chat/stream`, the run's own routes and `/approvals/{id}`.
class _Gateway {
  final sends = <Map<String, dynamic>>[];
  final polls = <int>[];
  final stops = <String>[];

  /// What each send answers, in turn; the last one repeats.
  List<FutureOr<http.StreamedResponse> Function()> answers = [];

  /// Every frame of the run, as (type, data); `/events` serves the ones after a number.
  List<(String, Map<String, dynamic>)> frames = [];
  String status = 'done';
  int failPolls = 0;
  bool runGone = false;
  String approval = 'pending';

  http.StreamedResponse run(Stream<List<int>> body) =>
      http.StreamedResponse(body, 200, headers: {'x-run-id': 'run-1'});

  /// The run's first [count] frames, and then the connection is gone.
  Stream<List<int>> dropAfter(int count) async* {
    for (var i = 0; i < count; i++) {
      yield utf8.encode('id: ${i + 1}\nevent: ${frames[i].$1}\ndata: ${jsonEncode(frames[i].$2)}\n\n');
    }
    if (count < frames.length) throw http.ClientException('Connection closed');
  }

  http.StreamedResponse refusal(int status, Map<String, dynamic> body) =>
      http.StreamedResponse(Stream.value(utf8.encode(jsonEncode(body))), status);

  Future<http.StreamedResponse> _handle(http.BaseRequest request, http.ByteStream body) async {
    http.StreamedResponse json(Object value) =>
        http.StreamedResponse(Stream.value(utf8.encode(jsonEncode(value))), 200, headers: {'content-type': 'application/json'});
    final path = request.url.path;
    if (path.endsWith('/chat/stream')) {
      sends.add(jsonDecode(await body.bytesToString()) as Map<String, dynamic>);
      return answers[(sends.length - 1).clamp(0, answers.length - 1)]();
    }
    if (path.endsWith('/stop')) {
      stops.add(path);
      return json({'stopped': true, 'status': 'stopped'});
    }
    if (path.endsWith('/events')) {
      final after = int.parse(request.url.queryParameters['after']!);
      polls.add(after);
      if (failPolls > 0) {
        failPolls--;
        throw http.ClientException('No route to host');
      }
      if (runGone) return refusal(404, {'error': 'run_not_found', 'message': 'run not found'});
      return json({
        'status': status,
        'frames': [
          for (var i = after; i < frames.length; i++) {'seq': i + 1, 'type': frames[i].$1, 'data': frames[i].$2},
        ],
        'last_seq': frames.length,
        'gap': false,
        'done': status != 'running',
      });
    }
    if (path.contains('/approvals/')) return json({'status': approval});
    return refusal(404, {'error': 'not_found', 'message': path});
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late _Gateway gateway;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    gateway = _Gateway()
      ..frames = [
        ('step', {'step_id': 's1', 'kind': 'tool', 'status': 'running', 'description': 'List the files'}),
        ('step', {'step_id': 's1', 'kind': 'tool', 'status': 'succeeded', 'description': 'List the files'}),
        ('token', {'text': 'Here is '}),
        ('token', {'text': 'my review.'}),
        ('done', {'turn_id': 'turn-2', 'pending_tool_calls': <Object>[]}),
      ];
    gateway.answers = [() => gateway.run(gateway.dropAfter(gateway.frames.length))];
  });

  tearDown(() => db.close());

  ProviderContainer app({bool phone = true}) {
    final client = MockClient.streaming(gateway._handle);
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWith((ref) => db),
      tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: client)),
      cloudRunsClientProvider.overrideWith((ref) => CloudRunsClient(ref, httpClient: client)),
      sseAgentClientProvider.overrideWith((ref) => SseAgentClient(
            ref,
            httpClient: client,
            serverRunsComputerTurns: phone,
            retryDelay: (_) => const Duration(milliseconds: 1),
          )),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  Future<List<Message>> replies() async => [
        for (final m in await (db.select(db.messages)..orderBy([(m) => OrderingTerm(expression: m.rowId)])).get())
          if (m.role == 'assistant') m,
      ];

  Future<void> insert(String id, String role, String content, int second, {TurnMeta? meta}) =>
      db.into(db.messages).insert(MessagesCompanion.insert(
            id: id,
            conversationId: 'c1',
            role: role,
            content: content,
            createdAt: DateTime.now().subtract(Duration(seconds: 100 - second)),
            agentId: Value(role == 'assistant' ? 'engineer' : null),
            turnMetaJson: Value(meta?.encode()),
          ));

  Future<ProviderContainer> held() async {
    await insert('u1', 'user', 'review the site', 1);
    await insert('a1', 'assistant', 'Two commands wait.', 2,
        meta: const TurnMeta(turnId: 'turn-1', pendingToolCalls: [_call], workspaceRoot: r'E:\VELVET'));
    final container = app();
    container.read(pendingConfirmationProvider.notifier).addPending([_call]);
    return container;
  }

  Future<bool> send(ProviderContainer app, {String? folder = r'E:\VELVET'}) => app
      .read(chatRepositoryProvider)
      .sendChatMessage(conversationId: 'c1', userContent: 'review the site', agentId: 'engineer', workspaceRoot: folder);

  group('which turns the server holds', () {
    test('one in a folder on the computer, from a phone', () async {
      await send(app());
      expect(gateway.sends.single['detach'], isTrue);
    });

    test('not an ordinary chat, and not one from the desktop app', () async {
      gateway.answers = [
        () => http.StreamedResponse(gateway.dropAfter(gateway.frames.length), 200),
      ];
      await send(app(), folder: null);
      await send(app(phone: false));
      expect([for (final s in gateway.sends) s.containsKey('detach')], [false, false]);
    });

    test('a server that does not hold turns gets the request as before', () async {
      gateway.answers = [
        () => gateway.refusal(400, {'error': 'server_run_disabled', 'message': 'off'}),
        () => http.StreamedResponse(gateway.dropAfter(gateway.frames.length), 200),
      ];
      expect(await send(app()), isTrue);
      expect([for (final s in gateway.sends) s['detach']], [true, null]);
      expect((await replies()).single.content, 'Here is my review.');
    });
  });

  group('a lost connection', () {
    test('is followed again from where it broke, and nothing shows twice', () async {
      gateway
        ..answers = [() => gateway.run(gateway.dropAfter(3))]
        ..failPolls = 2;
      expect(await send(app()), isTrue);
      final reply = (await replies()).single;
      expect(reply.content, 'Here is my review.');
      expect(TurnMeta.decode(reply.turnMetaJson).interrupted, isFalse);
      expect(gateway.polls, [3, 3, 3]);
      expect(gateway.sends, hasLength(1));
      expect(gateway.stops, isEmpty);
    });

    test('before the first frame is followed from the start', () async {
      gateway.answers = [() => gateway.run(gateway.dropAfter(0))];
      expect(await send(app()), isTrue);
      expect((await replies()).single.content, 'Here is my review.');
    });

    test('keeps what arrived when the server no longer has the run', () async {
      gateway
        ..answers = [() => gateway.run(gateway.dropAfter(3))]
        ..runGone = true;
      await send(app());
      final reply = (await replies()).single;
      expect(reply.content, 'Here is ');
      expect(TurnMeta.decode(reply.turnMetaJson).interrupted, isTrue);
    });
  });

  group('Stop', () {
    test('stops the run on the server, not only this phone\'s view of it', () async {
      final open = StreamController<List<int>>();
      addTearDown(() => unawaited(open.close()));
      gateway.answers = [() => gateway.run(open.stream)];
      final container = app();
      final sent = send(container);
      while (gateway.sends.isEmpty) {
        await Future<void>.delayed(const Duration(milliseconds: 1));
      }
      await Future<void>.delayed(const Duration(milliseconds: 20));
      container.read(chatRepositoryProvider).stopStreaming('c1');
      await sent;
      await Future<void>.delayed(const Duration(milliseconds: 20));
      expect(gateway.stops, ['/api/v3/chat/runs/run-1/stop']);
    });

    test('pressed before the server answered still stops the run', () async {
      final answer = Completer<http.StreamedResponse>();
      gateway.answers = [() => answer.future];
      final container = app();
      final sent = send(container);
      while (gateway.sends.isEmpty) {
        await Future<void>.delayed(const Duration(milliseconds: 1));
      }
      container.read(chatRepositoryProvider).stopStreaming('c1');
      await sent;
      answer.complete(gateway.run(gateway.dropAfter(0)));
      await Future<void>.delayed(const Duration(milliseconds: 20));
      expect(gateway.stops, hasLength(1));
    });

    test('a finished turn stops nothing', () async {
      await send(app());
      expect(gateway.stops, isEmpty);
    });
  });

  group('an approval', () {
    Future<bool> approve(ProviderContainer app) =>
        app.read(chatRepositoryProvider).confirmPendingCalls(conversationId: 'c1', calls: [_call]);

    test('whose answer drops goes on, and its card closes', () async {
      final container = await held();
      gateway.answers = [() => gateway.run(gateway.dropAfter(1))];
      expect(await approve(container), isTrue);
      expect((await replies()).last.content, 'Here is my review.');
      expect(container.read(pendingConfirmationProvider), isEmpty);
    });

    test('that drops before the server answered finds the run it started', () async {
      final container = await held();
      gateway.answers = [
        () => throw http.ClientException('Connection reset'),
        () => gateway.refusal(409, {'error': 'turn_in_progress', 'message': 'busy', 'run_id': 'run-1'}),
      ];
      expect(await approve(container), isTrue);
      expect([for (final s in gateway.sends) s['approval_ids']], [['apr.t1.n1'], ['apr.t1.n1']]);
      expect((await replies()).last.content, 'Here is my review.');
      expect(container.read(pendingConfirmationProvider), isEmpty);
    });

    test('the server took although the answer never came closes the card and says so', () async {
      final container = await held();
      gateway
        ..answers = [() => throw http.ClientException('Connection reset')]
        ..approval = 'approved';
      await approve(container);
      expect((await replies()).last.content, kChatApprovalAlreadyUsedText);
      expect(container.read(pendingConfirmationProvider), isEmpty);
    });

    test('that never reached the server keeps its card, and Try again gives the same one', () async {
      final container = await held();
      gateway.answers = [() => throw http.ClientException('No route to host')];
      await approve(container);
      expect(container.read(pendingConfirmationProvider), hasLength(1));
      final failed = (await replies()).last;
      expect(isChatConnectionErrorText(failed.content), isTrue);

      gateway
        ..sends.clear()
        ..answers = [() => gateway.run(gateway.dropAfter(gateway.frames.length))];
      expect(
        await container.read(chatRepositoryProvider).retryLastFailedTurn(conversationId: 'c1', errorMessageId: failed.id),
        isTrue,
      );
      expect(gateway.sends.single['approval_ids'], ['apr.t1.n1']);
      expect([for (final m in await replies()) m.id], isNot(contains(failed.id)));
      expect((await replies()).last.content, 'Here is my review.');
      expect(container.read(pendingConfirmationProvider), isEmpty);
    });

    test('an ordinary message is never sent twice by itself', () async {
      gateway.answers = [() => throw http.ClientException('Connection reset')];
      expect(await send(app()), isFalse);
      expect(gateway.sends, hasLength(1));
    });
  });

  group('an app that was closed while the turn went on', () {
    Future<void> reopened(ProviderContainer app) async {
      await app.read(chatRepositoryProvider).recoverInterruptedTurns(conversationId: 'c1');
      await Future<void>.delayed(const Duration(milliseconds: 50));
    }

    test('finishes the reply from the run', () async {
      await insert('u1', 'user', 'review the site', 1);
      await insert('a1', 'assistant', 'Here is ', 2, meta: const TurnMeta(inProgress: true, serverRunId: 'run-1'));
      final container = app();
      await reopened(container);
      final reply = (await replies()).single;
      expect(reply.content, 'Here is my review.');
      final meta = TurnMeta.decode(reply.turnMetaJson);
      expect((meta.inProgress, meta.interrupted), (false, false));
      expect(container.read(streamingMessagesProvider), isEmpty);
      expect(gateway.sends, isEmpty);
    });

    test('closes the card of the approval that run was given', () async {
      final container = await held();
      await insert('a2', 'assistant', '', 3,
          meta: const TurnMeta(inProgress: true, serverRunId: 'run-1', approvalIds: ['apr.t1.n1']));
      await reopened(container);
      expect((await replies()).last.content, 'Here is my review.');
      expect(container.read(pendingConfirmationProvider), isEmpty);
    });

    test('keeps the text it had when the run is gone', () async {
      await insert('u1', 'user', 'review the site', 1);
      await insert('a1', 'assistant', 'Here is ', 2, meta: const TurnMeta(inProgress: true, serverRunId: 'run-1'));
      gateway.runGone = true;
      await reopened(app());
      final reply = (await replies()).single;
      expect(reply.content, 'Here is ');
      expect(TurnMeta.decode(reply.turnMetaJson).interrupted, isTrue);
    });
  });
}
