import 'dart:io';

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';
import 'package:aura_client/desktop/remote/remote_session_publisher.dart';
import 'package:flutter_test/flutter_test.dart';

class _Fake implements RemoteControlClient {
  List<LinkedPhone> phonesNow = const [LinkedPhone(linkId: 'l1', phoneName: 'Pixel')];
  String heartbeatStatus = 'active';
  Object? heartbeatError;
  bool failEvents = false;
  bool failCommands = false;
  final beats = <String>[];
  final projects = <String>[];
  final sessions = <String>[];
  final batches = <List<Map<String, dynamic>>>[];
  final cursorsAsked = <int>[];
  List<RemoteCommand> pending = const [];

  @override
  Future<List<LinkedPhone>> phones() async => phonesNow;
  @override
  Future<String> heartbeat(String linkId) async {
    beats.add(linkId);
    if (heartbeatError != null) throw heartbeatError!;
    return heartbeatStatus;
  }

  @override
  Future<void> putProject(String linkId, String projectId, {required String name, int? fileCount, String? branch}) async =>
      projects.add('$linkId/$projectId/$name/$fileCount');
  @override
  Future<void> putSession(String linkId, String sessionId, {required String projectId, required String title, required String status}) async =>
      sessions.add('$linkId/$sessionId/$status');
  @override
  Future<int> postEvents(String linkId, String sessionId, List<Map<String, dynamic>> events) async {
    if (failEvents) throw Exception('down');
    batches.add(events);
    return batches.length;
  }

  @override
  Future<List<RemoteCommand>> commands(String linkId, String sessionId, {required int after}) async {
    if (failCommands) throw Exception('down');
    cursorsAsked.add(after);
    return pending.where((c) => c.seq > after).toList();
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

PublishedMessage msg(String id, String text, {String role = 'user'}) => PublishedMessage(id: id, role: role, text: text);

void main() {
  late _Fake fake;
  late DateTime clock;
  late RemoteSessionPublisher pub;

  setUp(() {
    fake = _Fake();
    clock = DateTime.utc(2026, 12, 5, 10);
    pub = RemoteSessionPublisher(fake, now: () => clock);
  });

  test('with no linked phone nothing is sent at all', () async {
    fake.phonesNow = const [];
    await pub.refreshLinks();
    await pub.heartbeatDue();
    await pub.publishProject(projectId: 'p', name: 'x');
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: [msg('1', 'hi')]);
    expect(fake.beats, isEmpty);
    expect(fake.projects, isEmpty);
    expect(fake.sessions, isEmpty);
    expect(fake.batches, isEmpty);
  });

  test('a restarted IDE resumes its links from the server: no re-pairing', () async {
    expect(pub.hasLinks, isFalse);
    await pub.refreshLinks();
    expect(pub.hasLinks, isTrue);
    await pub.heartbeatDue();
    expect(fake.beats, ['l1']);
  });

  test('heartbeats follow the cadence, slower while idle', () async {
    await pub.refreshLinks();
    await pub.heartbeatDue();
    clock = clock.add(const Duration(seconds: 29));
    await pub.heartbeatDue();
    expect(fake.beats, hasLength(1));
    clock = clock.add(const Duration(seconds: 2));
    await pub.heartbeatDue();
    expect(fake.beats, hasLength(2));

    fake.heartbeatStatus = 'idle_disconnected';
    clock = clock.add(const Duration(seconds: 31));
    await pub.heartbeatDue();
    expect(pub.links['l1']!.health, LinkHealth.idle);
    clock = clock.add(const Duration(seconds: 60));
    await pub.heartbeatDue();
    expect(fake.beats, hasLength(3)); // not due yet at the idle cadence
    clock = clock.add(const Duration(seconds: 61));
    await pub.heartbeatDue();
    expect(fake.beats, hasLength(4));
  });

  test('nothing is published to an idle link (the phone revives it, not the IDE)', () async {
    await pub.refreshLinks();
    fake.heartbeatStatus = 'idle_disconnected';
    await pub.heartbeatDue();
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: [msg('1', 'hi')]);
    expect(fake.batches, isEmpty);
  });

  test('an unlinked phone (404) is forgotten', () async {
    await pub.refreshLinks();
    fake.heartbeatError = const AuraApiError(error: 'nf', message: 'x', retryable: false, statusCode: 404);
    await pub.heartbeatDue();
    expect(pub.hasLinks, isFalse);
  });

  test('a failing heartbeat backs off, doubling to the cap', () async {
    await pub.refreshLinks();
    fake.heartbeatError = Exception('offline');
    var last = Duration.zero;
    for (var i = 0; i < 8; i++) {
      await pub.heartbeatDue();
      last = pub.links['l1']!.backoff;
      clock = clock.add(const Duration(seconds: 130));
    }
    expect(last, const Duration(seconds: 120));
  });

  test('messages are sent once, in order, and a failed send is retried', () async {
    await pub.refreshLinks();
    fake.failEvents = true;
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: [msg('1', 'a'), msg('2', 'b', role: 'assistant')]);
    expect(fake.batches, isEmpty);
    fake.failEvents = false;
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: [msg('1', 'a'), msg('2', 'b', role: 'assistant')]);
    expect(fake.batches.single.map((e) => e['text']), ['a', 'b']);
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'done', messages: [msg('1', 'a'), msg('2', 'b', role: 'assistant'), msg('3', 'c')]);
    expect(fake.batches, hasLength(2));
    expect(fake.batches.last.single['text'], 'c');
  });

  test('batches are capped at 50 and long text is cut to the contract limit', () async {
    await pub.refreshLinks();
    final many = [for (var i = 0; i < 120; i++) msg('m$i', 'x')];
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: many);
    expect(fake.batches.map((b) => b.length), [50, 50, 20]);
    await pub.publishSession(sessionId: 's2', projectId: 'p', title: 't', status: 'running', messages: [msg('big', 'y' * 9000)]);
    expect((fake.batches.last.single['text'] as String).length, maxEventTextChars);
  });

  test('empty messages are not published', () async {
    await pub.refreshLinks();
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: [msg('1', '  ')]);
    expect(fake.batches, isEmpty);
  });

  test('commands: message and stop are emitted, unknown kinds dropped, the cursor advances', () async {
    await pub.refreshLinks();
    final got = <RemoteCommand>[];
    final sub = pub.commands.listen(got.add);
    await pub.pollCommands('s'); // the first poll only seeds the cursor (nothing pending yet)
    fake.pending = const [
      RemoteCommand(seq: 1, kind: 'message', text: 'run the tests'),
      RemoteCommand(seq: 2, kind: 'approve', text: 'x'),
      RemoteCommand(seq: 3, kind: 'stop'),
      RemoteCommand(seq: 4, kind: 'message', text: '  '),
    ];
    fake.cursorsAsked.clear();
    await pub.pollCommands('s');
    await pub.pollCommands('s');
    await Future<void>.delayed(Duration.zero);
    await sub.cancel();
    expect(got.map((c) => c.kind), ['message', 'stop']);
    // Each command says which link it came over, so a relayed message runs as the phone's.
    expect(got.map((c) => c.linkId), ['l1', 'l1']);
    expect(fake.cursorsAsked, [0, 4]);
  });

  test('a fresh publisher does not replay the commands the server already holds (audit C2)', () async {
    fake.pending = const [
      RemoteCommand(seq: 1, kind: 'message', text: 'old task'),
      RemoteCommand(seq: 2, kind: 'stop'),
      RemoteCommand(seq: 3, kind: 'message', text: 'another old task'),
    ];
    await pub.refreshLinks();
    final got = <RemoteCommand>[];
    final sub = pub.commands.listen(got.add);
    await pub.pollCommands('s');
    await pub.pollCommands('s');
    await Future<void>.delayed(Duration.zero);
    expect(got, isEmpty);

    fake.pending = [...fake.pending, const RemoteCommand(seq: 4, kind: 'message', text: 'new task')];
    await pub.pollCommands('s');
    await pub.pollCommands('s');
    await Future<void>.delayed(Duration.zero);
    await sub.cancel();
    expect(got.map((c) => c.seq), [4]);
    expect(got.single.text, 'new task');
  });

  test('a failed seeding poll never emits the backlog on the retry', () async {
    fake.pending = const [RemoteCommand(seq: 1, kind: 'message', text: 'old')];
    await pub.refreshLinks();
    final got = <RemoteCommand>[];
    final sub = pub.commands.listen(got.add);
    fake.failCommands = true;
    await pub.pollCommands('s');
    fake.failCommands = false;
    await pub.pollCommands('s');
    await Future<void>.delayed(Duration.zero);
    await sub.cancel();
    expect(got, isEmpty);
  });

  test('output blocks go out as one output event', () async {
    await pub.refreshLinks();
    await pub.publishOutput('s', [
      {'type': 'command', 'command': 'pytest', 'exit_code': 1},
    ]);
    expect(fake.batches.single.single['kind'], 'output');
    await pub.publishOutput('s', const []);
    expect(fake.batches, hasLength(1));
  });

  test('a turn\'s steps go out live, again only when they change, and before its reply', () async {
    await pub.refreshLinks();
    PublishedTurnSteps turn(List<PublishedStep> steps) => PublishedTurnSteps(messageId: 'reply-1', steps: steps);
    const reading = PublishedStep(stepId: 's1', status: 'running', label: 'Reading server.js');
    await pub.publishSession(
      sessionId: 's',
      projectId: 'p',
      title: 't',
      status: 'running',
      messages: [msg('1', 'Add pagination')],
      steps: [turn([reading])],
    );
    expect(fake.batches.single.map((e) => e['kind']), ['message', 'step']);
    final first = fake.batches.single.last;
    expect(first['step_id'], 'reply-1:s1');
    expect(first['status'], 'running');
    expect(first['text'], 'Reading server.js');

    // Nothing changed: nothing is sent.
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: [msg('1', 'Add pagination')], steps: [turn([reading])]);
    expect(fake.batches, hasLength(1));

    // The step finished and the reply is written: the new status goes first, then the reply.
    await pub.publishSession(
      sessionId: 's',
      projectId: 'p',
      title: 't',
      status: 'done',
      messages: [msg('1', 'Add pagination'), msg('reply-1', 'Done: 3 files changed', role: 'assistant')],
      steps: [turn([const PublishedStep(stepId: 's1', status: 'done', label: 'Reading server.js')])],
    );
    expect(fake.batches.last.map((e) => e['kind']), ['step', 'message']);
    expect(fake.batches.last.first['status'], 'succeeded', reason: 'the chat\'s "done" is the contract\'s "succeeded"');
  });

  test('a step status the contract does not know is sent as none, and ids stay within the contract', () async {
    expect(remoteStepStatus('degraded'), isNull);
    expect(remoteStepStatus('blocked'), 'blocked');
    final id = remoteStepId('7c9e6679-7425-40de-944b-e07fc1f90ae7', 'tool call #1 / ${'x' * 80}');
    expect(id, matches(RegExp(r'^[A-Za-z0-9._:-]{1,64}$')));
    expect(id, startsWith('7c9e6679-7425-40:toolcall1'));

    await pub.refreshLinks();
    await pub.publishSession(
      sessionId: 's',
      projectId: 'p',
      title: 't',
      status: 'running',
      messages: const [],
      steps: const [PublishedTurnSteps(messageId: 'r', steps: [PublishedStep(stepId: 'a', status: 'degraded', label: 'Checking')])],
    );
    expect(fake.batches.single.single.containsKey('status'), isFalse);
  });

  test('a failed step send is retried on the next round', () async {
    await pub.refreshLinks();
    const steps = [PublishedTurnSteps(messageId: 'r', steps: [PublishedStep(stepId: 'a', status: 'running', label: 'Testing')])];
    fake.failEvents = true;
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: const [], steps: steps);
    fake.failEvents = false;
    await pub.publishSession(sessionId: 's', projectId: 'p', title: 't', status: 'running', messages: const [], steps: steps);
    expect(fake.batches.single.single['step_id'], 'r:a');
  });

  test('there is no approval path in the remote code (phase 2 spec P1)', () {
    for (final f in Directory('lib/desktop/remote').listSync().whereType<File>()) {
      // Code only: the doc comments are allowed to say what the class does not do.
      final src = f.readAsLinesSync().where((l) => !l.trimLeft().startsWith('//')).join('\n');
      expect(src.contains('approval_ids'), isFalse, reason: f.path);
      expect(src.contains('/approvals'), isFalse, reason: f.path);
      expect(RegExp(r'Future<\w+> (approve|confirm)\w*\(').hasMatch(src), isFalse, reason: f.path);
    }
  });
}
