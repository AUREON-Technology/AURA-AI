// "Describe a task": `POST /voice/task` (reads a request into a structured task, starts nothing)
// followed by `POST /agents/tasks` only after the person taps Send.
//
// Contract from aura_core/api/v3.py `voice_to_task`: a form with `text` (or an audio `file`),
// `language`, `refine`; the answer is `{goal, constraints[], repository, deliverable, priority,
// ambiguities[], needs_clarification, questions[{field, question, options?}], transcript,
// suggested_request?: {goal, priority, persona_hint?}, started: false}`. `suggested_request` is sent
// only when nothing needs asking, and its `persona_hint` is not a field of `POST /agents/tasks`
// (which forbids unknown fields), so the app never forwards it. Real page, clients and
// AuraApiClient; the gateway is a MockClient.

import 'dart:convert';

import 'package:aura_client/core/ai/voice/voice_client.dart';
import 'package:aura_client/core/ai/voice/voice_task.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/engineering/presentation/describe_task_page.dart';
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

http.Response _json(Object body, [int status = 200]) => http.Response.bytes(utf8.encode(jsonEncode(body)), status,
    headers: {'content-type': 'application/json; charset=utf-8'});

Map<String, dynamic> _ready({
  String goal = 'Summarise last month\'s incidents',
  String? priority = 'high',
  String? hint,
  String transcript = 'summarise last month incidents as a report, high priority',
}) =>
    {
      'goal': goal,
      'constraints': <String>[],
      'repository': null,
      'deliverable': 'report',
      'priority': priority,
      'ambiguities': <Object>[],
      'needs_clarification': false,
      'questions': <Object>[],
      'transcript': transcript,
      'suggested_request': {
        'goal': '$goal.\nDeliverable: a report',
        'priority': priority ?? 'normal',
        'persona_hint': ?hint,
      },
      'started': false,
    };

Map<String, dynamic> _needs(List<Map<String, dynamic>> questions, {String transcript = 'fix the login bug'}) => {
      'goal': 'fix the login bug',
      'constraints': <String>[],
      'repository': null,
      'deliverable': null,
      'priority': null,
      'ambiguities': [
        for (final q in questions) {'field': q['field'], 'reason': 'missing', 'blocking': true},
      ],
      'needs_clarification': true,
      'questions': questions,
      'transcript': transcript,
      'suggested_request': null,
      'started': false,
    };

class _Rig {
  /// Answers for `/voice/task`, in order (the last repeats).
  final List<http.Response Function()> extractAnswers = [];
  final List<Map<String, String>> extractForms = [];
  final List<http.Request> submitRequests = [];

  /// What the next `POST /agents/tasks` answers; null answers 202 with task t9.
  List<http.Response Function()> submitAnswers = [];

  http.Client client() => MockClient((request) async {
        if (request.method == 'POST' && request.url.path == '/api/v3/voice/task') {
          extractForms.add(Uri.splitQueryString(request.body));
          final index = extractForms.length - 1;
          final answer = extractAnswers[index < extractAnswers.length ? index : extractAnswers.length - 1];
          return answer();
        }
        if (request.method == 'POST' && request.url.path == '/api/v3/agents/tasks') {
          submitRequests.add(request);
          final index = submitRequests.length - 1;
          if (index < submitAnswers.length) return submitAnswers[index]();
          return _json({
            'task': {'id': 't9', 'goal': 'g', 'persona': 'analyst', 'status': 'queued', 'created_at': '2026-12-01T10:00:00Z'},
            'idempotent_replay': false,
          }, 202);
        }
        return _json({'error': 'not_found', 'message': 'no route'}, 404);
      });
}

Widget _app(_Rig rig, {bool isWeb = true, Locale locale = const Locale('en')}) {
  final router = GoRouter(
    initialLocation: '/engineer-tasks/describe',
    routes: [
      GoRoute(path: '/engineer-tasks/describe', builder: (_, _) => DescribeTaskPage(isWeb: isWeb)),
      GoRoute(path: '/engineer-tasks/:id', builder: (_, state) => Scaffold(body: Text('task ${state.pathParameters['id']}'))),
    ],
  );
  return ProviderScope(
    retry: (_, _) => null,
    overrides: [
      authProvider.overrideWith(_SignedIn.new),
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, rig.client())),
      voiceClientProvider.overrideWith((ref) => VoiceClient(ref, httpClient: rig.client())),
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

Future<void> _type(WidgetTester tester, String key, String text) async {
  await tester.enterText(find.byKey(ValueKey(key)), text);
  await tester.pump();
}

Future<void> _tap(WidgetTester tester, String key) async {
  final finder = find.byKey(ValueKey(key));
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('VoiceClient.extractTask', () {
    test('posts a url-encoded form with the text and reads the draft', () async {
      http.Request? seen;
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        voiceClientProvider.overrideWith((ref) => VoiceClient(ref, httpClient: MockClient((request) async {
              seen = request;
              return _json(_ready(hint: 'engineer'));
            }))),
      ]);
      addTearDown(container.dispose);

      final draft = await container.read(voiceClientProvider).extractTask('write it up', language: 'ar', refine: false);

      expect(seen!.method, 'POST');
      expect(seen!.url.path, '/api/v3/voice/task');
      expect(seen!.headers['content-type'], startsWith('application/x-www-form-urlencoded'));
      expect(seen!.headers['Authorization'], 'Bearer jwt');
      expect(Uri.splitQueryString(seen!.body), {'text': 'write it up', 'language': 'ar', 'refine': 'false'});
      expect(draft.isReady, isTrue);
      expect(draft.suggestedGoal, contains('Deliverable: a report'));
      expect(draft.suggestedPriority, 'high');
      expect(draft.suggestedPersonaHint, 'engineer');
    });

    test('an unknown priority is dropped, not forwarded', () async {
      final draft = VoiceTaskDraft.tryParse({
        ..._ready(),
        'suggested_request': {'goal': 'x', 'priority': 'urgent'},
      });
      expect(draft!.suggestedPriority, isNull);
    });

    test('a 429 is thrown as an error with its status, a 401 is retried once', () async {
      var calls = 0;
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Token(ref)),
        voiceClientProvider.overrideWith((ref) => VoiceClient(ref, httpClient: MockClient((request) async {
              calls++;
              if (calls == 1) return _json({'error': 'unauthorized'}, 401);
              return _json({'error': 'rate_limited', 'message': 'slow down'}, 429);
            }))),
      ]);
      addTearDown(container.dispose);
      await expectLater(
        container.read(voiceClientProvider).extractTask('x'),
        throwsA(isA<AuraApiError>().having((e) => e.statusCode, 'statusCode', 429)),
      );
      expect(calls, 2);
    });
  });

  group('DescribeTaskPage', () {
    testWidgets('a clear request is read, confirmed, and only then sent, once, with one key', (tester) async {
      final rig = _Rig()..extractAnswers.add(() => _json(_ready(hint: 'engineer')));
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();

      // The button stays off until there is text.
      expect(tester.widget<AuraButton>(find.byKey(const ValueKey('describe-task-check'))).onPressed, isNull);
      await _type(tester, 'describe-task-input', 'summarise last month incidents as a report, high priority');
      await _tap(tester, 'describe-task-check');

      expect(rig.extractForms.single['text'], 'summarise last month incidents as a report, high priority');
      // Read, but nothing is sent yet.
      expect(rig.submitRequests, isEmpty);
      expect(find.byKey(const ValueKey('describe-task-goal')), findsOneWidget);
      expect(tester.widget<SelectableText>(find.byKey(const ValueKey('describe-task-goal'))).data,
          contains('Deliverable: a report'));
      expect(tester.widget<Text>(find.byKey(const ValueKey('describe-task-priority'))).data, 'High');

      await _tap(tester, 'describe-task-send');

      expect(rig.submitRequests, hasLength(1));
      final request = rig.submitRequests.single;
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      expect(body['goal'], contains('Summarise last month'));
      expect(body['priority'], 'high');
      // The hint is not an accepted field (the route forbids unknown ones), and D-6 sends it to the analyst.
      expect(body.containsKey('persona_hint'), isFalse);
      expect(body['persona'], 'analyst');
      // The key the server dedupes on is the body's `client_request_id` and the header, and they agree.
      expect(body['client_request_id'], isNotEmpty);
      expect(request.headers['Idempotency-Key'], body['client_request_id']);
      expect(find.text('task t9'), findsOneWidget);
    });

    testWidgets('nothing is sent to /agents/tasks without the Send tap', (tester) async {
      final rig = _Rig()..extractAnswers.add(() => _json(_ready()));
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'a clear request');
      await _tap(tester, 'describe-task-check');
      await tester.pump(const Duration(seconds: 5));
      expect(rig.submitRequests, isEmpty);
      // Edit goes back to the text, kept.
      await _tap(tester, 'describe-task-edit');
      expect(tester.widget<TextField>(find.descendant(of: find.byKey(const ValueKey('describe-task-input')), matching: find.byType(TextField))).controller!.text,
          'a clear request');
    });

    testWidgets('questions are asked, the answers go back with the request, then it is confirmed', (tester) async {
      final rig = _Rig()
        ..extractAnswers.addAll([
          () => _json(_needs([
                {'field': 'repository', 'question': 'Which repository is this for?'},
                {
                  'field': 'deliverable',
                  'question': 'What should I hand back?',
                  'options': ['pull_request', 'summary', 'report'],
                },
              ])),
          () => _json(_ready(goal: 'Fix the login bug')),
        ]);
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'fix the login bug');
      await _tap(tester, 'describe-task-check');

      expect(find.text('Which repository is this for?'), findsOneWidget);
      expect(find.text('What should I hand back?'), findsOneWidget);
      // Checking again with nothing answered asks for an answer instead of calling the server.
      await _tap(tester, 'describe-task-recheck');
      expect(find.byKey(const ValueKey('describe-task-error')), findsOneWidget);
      expect(rig.extractForms, hasLength(1));

      await _type(tester, 'describe-task-answer-0', 'acme/api');
      await _tap(tester, 'describe-task-option-1-pull_request');
      await _tap(tester, 'describe-task-recheck');

      // The request again, with each answer added in words the server's reader recognises.
      expect(rig.extractForms, hasLength(2));
      expect(rig.extractForms.last['text'], 'fix the login bug\nacme/api\nDeliver it as a pull request.');
      expect(rig.submitRequests, isEmpty);
      expect(find.byKey(const ValueKey('describe-task-goal')), findsOneWidget);
    });

    testWidgets('"use it as written" goes ahead with the words and answers, labelled', (tester) async {
      final rig = _Rig()
        ..extractAnswers.add(() => _json(_needs([
              {'field': 'repository', 'question': 'Which repository is this for?'},
              {'field': 'deliverable', 'question': 'What should I hand back?', 'options': ['pull_request', 'answer']},
            ])));
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'fix the login bug');
      await _tap(tester, 'describe-task-check');
      await _type(tester, 'describe-task-answer-0', 'acme/api');
      await _tap(tester, 'describe-task-option-1-answer');
      await _tap(tester, 'describe-task-as-written');

      expect(rig.extractForms, hasLength(1));
      final goal = tester.widget<SelectableText>(find.byKey(const ValueKey('describe-task-goal'))).data!;
      expect(goal, 'fix the login bug\nRepository: acme/api\nDeliverable: an answer');
      await _tap(tester, 'describe-task-send');
      final body = jsonDecode(rig.submitRequests.single.body) as Map<String, dynamic>;
      expect(body['goal'], goal);
      expect(body.containsKey('priority'), isFalse);
    });

    testWidgets('a send that failed keeps its key, so a second tap cannot create a second task', (tester) async {
      final rig = _Rig()
        ..extractAnswers.add(() => _json(_ready()))
        ..submitAnswers = [
          () => _json({'error': 'internal', 'message': 'boom'}, 503),
          // The first attempt had in fact been accepted: the server replays it (HTTP 200).
          () => _json({
                'task': {'id': 't5', 'goal': 'g', 'persona': 'analyst', 'status': 'queued', 'created_at': '2026-12-01T10:00:00Z'},
                'idempotent_replay': true,
              }, 200),
        ];
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'a clear request');
      await _tap(tester, 'describe-task-check');
      await _tap(tester, 'describe-task-send');
      expect(find.byKey(const ValueKey('describe-task-error')), findsOneWidget);
      await _tap(tester, 'describe-task-send');

      expect(rig.submitRequests, hasLength(2));
      final keys = [for (final r in rig.submitRequests) (jsonDecode(r.body) as Map)['client_request_id']];
      expect(keys.first, keys.last);
      expect(find.text('task t5'), findsOneWidget);
    });

    testWidgets('a refusal the server will repeat frees the key', (tester) async {
      final rig = _Rig()
        ..extractAnswers.add(() => _json(_ready()))
        ..submitAnswers = [() => _json({'error': 'forbidden', 'message': 'no'}, 403)];
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'a clear request');
      await _tap(tester, 'describe-task-check');
      await _tap(tester, 'describe-task-send');
      await _tap(tester, 'describe-task-send');
      final keys = [for (final r in rig.submitRequests) (jsonDecode(r.body) as Map)['client_request_id']];
      expect(keys, hasLength(2));
      expect(keys.first, isNot(keys.last));
    });

    testWidgets('over the voice rate limit the text is kept and the person is told', (tester) async {
      final rig = _Rig()
        ..extractAnswers.add(() => http.Response(jsonEncode({'error': 'rate_limited', 'message': 'slow'}), 429,
            headers: {'retry-after': '20'}));
      await tester.pumpWidget(_app(rig));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'a clear request');
      await _tap(tester, 'describe-task-check');
      expect(find.byKey(const ValueKey('describe-task-error')), findsOneWidget);
      expect(find.byKey(const ValueKey('describe-task-input')), findsOneWidget);
      expect(rig.submitRequests, isEmpty);
    });

    testWidgets('the web has the text field and no microphone', (tester) async {
      final rig = _Rig();
      await tester.pumpWidget(_app(rig, isWeb: true));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('describe-task-input')), findsOneWidget);
      expect(find.byKey(const ValueKey('describe-task-mic')), findsNothing);
    });

    testWidgets('renders in Arabic on a small phone without an overflow, through every step', (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final rig = _Rig()
        ..extractAnswers.addAll([
          () => _json(_needs([
                {'field': 'deliverable', 'question': 'ماذا تريد أن أسلّمك؟', 'options': ['pull_request', 'summary']},
              ], transcript: 'أصلح مشكلة الدخول')),
          () => _json(_ready(goal: 'أصلح مشكلة الدخول')),
        ]);
      await tester.pumpWidget(_app(rig, locale: const Locale('ar')));
      await tester.pumpAndSettle();
      await _type(tester, 'describe-task-input', 'أصلح مشكلة الدخول');
      await _tap(tester, 'describe-task-check');
      expect(find.text('ماذا تريد أن أسلّمك؟'), findsOneWidget);
      await _tap(tester, 'describe-task-option-0-summary');
      await _tap(tester, 'describe-task-recheck');
      expect(find.byKey(const ValueKey('describe-task-goal')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
