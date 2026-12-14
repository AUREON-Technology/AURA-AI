// The Build screen as a conversation: under a finished Engineer turn the person can send the next
// message, the Engineer carries on in the same build (POST .../follow-up), and the next turn's page
// shows what was said before it.
//
// Real pages, repository and AuraApiClient; the gateway is a MockClient, so the assertions are
// about the requests sent and what the person sees.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/presentation/agent_task_detail_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Token extends TokenManager {
  _Token(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'user-1', email: 'a@example.com', displayName: 'A');

  @override
  Future<String?> getIdToken() async => null;
}

/// Hands each request straight to the MockClient (see `engineering_plan_review_test.dart`).
class _DirectApi extends AuraApiClient {
  _DirectApi(super.ref, this._client);
  final http.Client _client;

  @override
  Future<http.Response> request({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    final req = http.Request(method, Uri.parse('http://test.invalid$path'));
    if (idempotencyKey != null) req.headers['Idempotency-Key'] = idempotencyKey;
    if (body != null) req.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(req));
  }
}

const _delivery = {
  'repo': 'acme/app',
  'base': 'main',
  'target': 'cloud',
  'mode': 'pull_request',
  'agent_branch': 'aura/e1-todo-api',
};

Map<String, dynamic> _task(
  String id,
  String status, {
  String goal = 'Build a Todo API',
  String? message,
  Map<String, dynamic>? handoff,
  String persona = 'engineer',
}) =>
    {
      'id': id,
      'goal': goal,
      'persona': persona,
      'status': status,
      'created_at': '2026-12-14T10:00:00Z',
      'result': message == null ? null : {'message': message},
      'handoff': handoff,
      'delivery': _delivery,
    };

/// A build of one finished Engineer turn `e1`; a follow-up makes `f1`, which continues it.
class _Gateway {
  _Gateway({this.status = 'succeeded', this.refuse});

  String status;

  /// An error code the follow-up answers with instead of starting a turn.
  final String? refuse;
  bool continued = false;
  final List<http.Request> requests = [];

  Map<String, dynamic> e1() => _task('e1', status,
      message: 'Built the models and the routes.',
      handoff: continued ? const {'to_task_id': 'f1', 'to_kind': 'follow_up'} : null);

  Map<String, dynamic> f1() => _task('f1', 'running',
      goal: 'Add tests for the routes', handoff: const {'from_task_id': 'e1', 'kind': 'follow_up'});

  http.Client client() => MockClient((request) async {
        requests.add(request);
        final path = request.url.path;
        if (request.method == 'GET' && path == '/api/v3/agents/tasks/e1') {
          return http.Response(jsonEncode({'task': e1()}), 200);
        }
        if (request.method == 'GET' && path == '/api/v3/agents/tasks/f1') {
          return http.Response(jsonEncode({'task': f1()}), 200);
        }
        if (request.method == 'GET' && path.endsWith('/thread')) {
          return http.Response(jsonEncode({'tasks': [e1(), if (continued) f1()], 'count': continued ? 2 : 1}), 200);
        }
        if (request.method == 'POST' && path == '/api/v3/agents/tasks/e1/follow-up') {
          if (refuse != null) {
            return http.Response(jsonEncode({'error': refuse, 'message': 'refused'}), 409);
          }
          continued = true;
          return http.Response(jsonEncode({'task': f1(), 'plan_task': e1()}), 202);
        }
        return http.Response('{"error":"not_found","message":"no route"}', 404);
      });

  Iterable<http.Request> followUps() =>
      requests.where((r) => r.method == 'POST' && r.url.path.endsWith('/follow-up'));
}

Widget _app(http.Client client, {String initial = '/engineer-tasks/e1', Locale locale = const Locale('en')}) {
  final router = GoRouter(
    initialLocation: initial,
    routes: [
      GoRoute(path: '/engineer-tasks', builder: (_, _) => const SizedBox()),
      GoRoute(
        path: '/engineer-tasks/:id',
        builder: (_, state) => AgentTaskDetailPage(taskId: state.pathParameters['id']!),
      ),
    ],
  );
  return ProviderScope(
    retry: (_, _) => null,
    overrides: [
      authProvider.overrideWith(_SignedIn.new),
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      locale: locale,
      routerConfig: router,
    ),
  );
}

Future<void> _showKey(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.scrollUntilVisible(finder, 200, scrollable: find.byType(Scrollable).first);
  await tester.pumpAndSettle();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('the repository', () {
    test('followUp posts the message with its key; thread reads the build oldest first', () async {
      final gateway = _Gateway();
      final container = ProviderContainer(overrides: [
        authProvider.overrideWith(_SignedIn.new),
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, gateway.client())),
      ]);
      addTearDown(container.dispose);
      final repo = container.read(agentTaskRepositoryProvider);

      final result = await repo.followUp('e1', 'Add tests for the routes', clientRequestId: 'k-1');
      final sent = gateway.followUps().single;
      expect(sent.headers['Idempotency-Key'], 'k-1');
      expect(jsonDecode(sent.body), {'message': 'Add tests for the routes', 'client_request_id': 'k-1'});
      expect(result.task.id, 'f1');
      expect(result.task.isFollowUp, isTrue);

      final thread = await repo.thread('f1');
      expect(thread.map((t) => t.id), ['e1', 'f1']);
      expect(thread.first.nextTaskId, 'f1');
      expect(thread.first.acceptsFollowUp, isFalse);
    });

    test('only an ended, uncontinued Engineer turn takes a follow-up', () {
      AgentTask t(String status, {String persona = 'engineer', Map<String, dynamic>? handoff}) =>
          AgentTask.fromJson(_task('x', status, persona: persona, handoff: handoff));
      expect(t('succeeded').acceptsFollowUp, isTrue);
      expect(t('failed').acceptsFollowUp, isTrue);
      expect(t('cancelled').acceptsFollowUp, isTrue);
      expect(t('running').acceptsFollowUp, isFalse);
      expect(t('awaiting_approval').acceptsFollowUp, isFalse);
      expect(t('succeeded', persona: 'analyst').acceptsFollowUp, isFalse);
      expect(t('succeeded', handoff: const {'to_task_id': 'f1', 'to_kind': 'follow_up'}).acceptsFollowUp, isFalse);
    });
  });

  group('the Build screen', () {
    testWidgets('a finished turn takes the next message and opens the Engineer\'s next turn', (tester) async {
      final gateway = _Gateway();
      await tester.pumpWidget(_app(gateway.client()));
      await tester.pumpAndSettle();

      await _showKey(tester, 'agent-task-chat-field');
      expect(find.text('Message the Engineer'), findsOneWidget);
      // Nothing to send yet.
      expect(tester.widget<AuraButton>(find.byKey(const ValueKey('agent-task-chat-send'))).onPressed, isNull);

      await tester.enterText(find.byKey(const ValueKey('agent-task-chat-field')).first, 'Add tests for the routes');
      await tester.pumpAndSettle();
      await _showKey(tester, 'agent-task-chat-send');
      await tester.tap(find.byKey(const ValueKey('agent-task-chat-send')));
      await tester.pumpAndSettle();

      final sent = gateway.followUps().single;
      expect(jsonDecode(sent.body)['message'], 'Add tests for the routes');
      expect(sent.headers['Idempotency-Key'], startsWith('follow-up-e1-'));
      expect(find.text('Sent. The Engineer is on it.'), findsOneWidget);

      // The next turn's page: the earlier exchange above it, and no box until the turn ends.
      expect(find.text('Add tests for the routes'), findsWidgets);
      expect(find.byKey(const ValueKey('agent-task-conversation')), findsOneWidget);
      expect(find.byKey(const ValueKey('agent-task-turn-said-e1')), findsOneWidget);
      expect(find.text('Built the models and the routes.'), findsOneWidget);
      expect(find.byKey(const ValueKey('agent-task-chat-field')), findsNothing);
      await _showKey(tester, 'agent-task-chat-wait');
      expect(find.text('Open the turn this answers'), findsOneWidget);
    });

    testWidgets('a running turn says when the person can write', (tester) async {
      final running = _Gateway(status: 'running');
      await tester.pumpWidget(_app(running.client()));
      await tester.pumpAndSettle();
      await _showKey(tester, 'agent-task-chat-wait');
      expect(find.byKey(const ValueKey('agent-task-chat-field')), findsNothing);
    });

    testWidgets('a continued turn links onward instead of taking a second message', (tester) async {
      final continued = _Gateway()..continued = true;
      await tester.pumpWidget(_app(continued.client()));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('agent-task-chat-field')), findsNothing);
      expect(find.text('Open the next message in this build'), findsOneWidget);
    });

    testWidgets('a message the server refuses says why in plain words', (tester) async {
      final gateway = _Gateway(refuse: 'follow_up_taken');
      await tester.pumpWidget(_app(gateway.client()));
      await tester.pumpAndSettle();
      await _showKey(tester, 'agent-task-chat-field');
      await tester.enterText(find.byKey(const ValueKey('agent-task-chat-field')).first, 'One more change');
      await tester.pumpAndSettle();
      await _showKey(tester, 'agent-task-chat-send');
      await tester.tap(find.byKey(const ValueKey('agent-task-chat-send')));
      await tester.pumpAndSettle();
      expect(find.text('This build already has a newer message. Open it to carry on from there.'), findsOneWidget);
      // The message stays in the box to send again from the newer turn.
      expect(find.text('One more change'), findsOneWidget);
    });

    testWidgets('Arabic on a small phone: the conversation fits', (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final gateway = _Gateway()..continued = true;
      await tester.pumpWidget(_app(gateway.client(), initial: '/engineer-tasks/f1', locale: const Locale('ar')));
      await tester.pumpAndSettle();
      expect(find.text('قبل كده في البناء ده'), findsOneWidget);
      for (var i = 0; i < 8; i++) {
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -300), warnIfMissed: false);
        await tester.pumpAndSettle();
      }
      expect(tester.takeException(), isNull);
    });

    testWidgets('Arabic on a small phone: the message box fits', (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final open = _Gateway();
      await tester.pumpWidget(_app(open.client(), locale: const Locale('ar')));
      await tester.pumpAndSettle();
      await _showKey(tester, 'agent-task-chat-send');
      expect(find.text('ابعت رسالة للمهندس'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
