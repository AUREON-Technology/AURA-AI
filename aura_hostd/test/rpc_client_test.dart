import 'dart:math';
// Integration test for HostAgentClient's wire protocol against a real local WebSocket server --
// no mocking of dart:io, so this exercises the exact frame shapes the backend
// (aura_backend/aura_core/api/host_agent.py, adapters/host_agent.py) sends and expects:
//
//   server -> daemon: {"type": "call", "id": ..., "method": ..., "params": {...}}
//   daemon -> server: {"type": "auth", "token": ...} first, then
//                      {"type": "result", "id": ..., "result": {...}} or
//                      {"type": "error", "id": ..., "message": ...}
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:aura_hostd/src/approval_queue.dart';
import 'package:aura_hostd/src/backend_connection.dart';
import 'package:aura_hostd/src/config.dart';
import 'package:aura_hostd/src/containment.dart';
import 'package:aura_hostd/src/error_codes.dart';
import 'package:aura_hostd/src/isolated_task_registry.dart';
import 'package:aura_hostd/src/rpc_client.dart';
import 'package:aura_hostd/src/task_handler.dart';
import 'package:aura_hostd/src/workspace_store.dart';
import 'package:test/test.dart';

class _FakeServer {
  _FakeServer(this._httpServer, this._socketCompleter);

  final HttpServer _httpServer;
  final Completer<WebSocket> _socketCompleter;

  static Future<_FakeServer> start() async {
    final httpServer = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final completer = Completer<WebSocket>();
    httpServer.listen((request) async {
      final socket = await WebSocketTransformer.upgrade(request);
      completer.complete(socket);
    });
    return _FakeServer(httpServer, completer);
  }

  int get port => _httpServer.port;
  String get wsUrl => 'ws://127.0.0.1:$port/api/v3/host/agent';

  Future<WebSocket> get clientSocket => _socketCompleter.future;

  Future<void> close() => _httpServer.close(force: true);
}

/// The server side's upgrade completes before the client's own `WebSocket.connect` future does:
/// the client still has to read the 101 response, which can take more than one event-loop turn
/// when the machine is busy (the whole suite runs files in parallel). Waits for [condition] for up
/// to 5s instead of a single zero-delay turn, which failed intermittently under load. The test's
/// assertion that follows is unchanged; this only stops it running before the client could know.
/// Waits for [socket]'s first frame and keeps reading after it. `socket.first` stops listening,
/// so the `hello` that follows `auth` (audit D5) arrived on a socket nobody read, and on Windows
/// the connection then ended abnormally (1006) instead of with the close code under test.
Future<void> _firstFrame(WebSocket socket) {
  final first = Completer<void>();
  socket.listen((_) {
    if (!first.isCompleted) first.complete();
  }, onDone: () {
    if (!first.isCompleted) first.complete();
  });
  return first.future;
}

Future<void> _settle(bool Function() condition) async {
  final deadline = DateTime.now().add(const Duration(seconds: 5));
  while (!condition() && DateTime.now().isBefore(deadline)) {
    await Future<void>.delayed(const Duration(milliseconds: 5));
  }
}

void main() {
  // AUD-16: every paired computer reconnects at the same moment after each gateway redeploy.
  group('reconnect jitter', () {
    test('a wait is between half of the backoff and all of it', () {
      const backoff = Duration(seconds: 8);
      for (final draw in [0.0, 0.25, 0.5, 0.999]) {
        final wait = HostAgentClient.jittered(backoff, _FixedRandom(draw));
        expect(wait, greaterThanOrEqualTo(const Duration(seconds: 4)));
        expect(wait, lessThanOrEqualTo(backoff), reason: 'maxBackoff must still bound it');
      }
      expect(HostAgentClient.jittered(backoff, _FixedRandom(0)), const Duration(seconds: 4));
    });

    test('different draws give different waits, so a fleet does not return together', () {
      const backoff = Duration(seconds: 8);
      final waits = {for (final d in [0.1, 0.4, 0.7, 0.95]) HostAgentClient.jittered(backoff, _FixedRandom(d))};
      expect(waits.length, greaterThan(1));
    });
  });

  late _FakeServer server;

  setUp(() async {
    server = await _FakeServer.start();
  });

  tearDown(() async {
    await server.close();
  });

  test(
      'a run that finishes after the server closed the socket does not crash the daemon, which '
      'reconnects (INT-019)', () async {
    final workspace = Directory.systemTemp.createTempSync('aura_hostd_late_send_');
    addTearDown(() => workspace.deleteSync(recursive: true));
    final roots = WorkspaceRoots(const [])..addRoot(workspace.path, trusted: true);
    final sockets = StreamController<WebSocket>();
    final httpServer = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => httpServer.close(force: true));
    httpServer.listen((request) async => sockets.add(await WebSocketTransformer.upgrade(request)));
    final incoming = StreamIterator(sockets.stream);
    final logs = <String>[];
    final client = HostAgentClient(
      wsUrl: 'ws://127.0.0.1:${httpServer.port}/api/v3/host/agent',
      authToken: 't',
      taskHandler: TaskHandler(roots),
      logger: logs.add,
      minBackoff: const Duration(milliseconds: 20),
    );
    unawaited(client.run());
    addTearDown(client.stop);

    expect(await incoming.moveNext().timeout(const Duration(seconds: 5)), isTrue);
    final first = incoming.current;
    final firstFrames = StreamIterator(first);
    await firstFrames.moveNext(); // auth
    // And the hello that follows it (audit D5): left unread, the close below did not finish on
    // Windows before the late result was sent, so it looked delivered.
    await firstFrames.moveNext(); // hello
    // Prints, then keeps running past the close: both its stream frames and its result land on
    // a socket that is already gone.
    first.add(jsonEncode({
      'type': 'call',
      'id': 'late',
      'method': 'run',
      'params': {
        'command': ['sh', '-c', 'sleep 0.3; echo done'],
        'cwd': workspace.path,
        'timeout_s': 5,
      },
    }));
    await Future<void>.delayed(const Duration(milliseconds: 50));
    await first.close();

    expect(await incoming.moveNext().timeout(const Duration(seconds: 5)), isTrue,
        reason: 'the daemon reconnects after the drop');
    // Wait for the late result to be attempted on the closed socket. Bounded, not a fixed 600 ms:
    // on a Windows runner, starting `sh` alone can take longer than that.
    await _settle(() => logs.any((l) => l.contains('dropping')));
    expect(logs.where((l) => l.contains('dropping')), isNotEmpty);
    expect(client.isFinished, isFalse);
    await incoming.current.close();
  });

  test('stops reconnecting when the server refuses the credentials (4401)', () async {
    var connections = 0;
    final httpServer = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => httpServer.close(force: true));
    httpServer.listen((request) async {
      connections++;
      final socket = await WebSocketTransformer.upgrade(request);
      await _firstFrame(socket); // the auth frame
      await socket.close(4401);
    });
    final client = HostAgentClient(
      wsUrl: 'ws://127.0.0.1:${httpServer.port}/api/v3/host/agent',
      authToken: 'revoked-token',
      taskHandler: TaskHandler(WorkspaceRoots(const [])),
      logger: (_) {},
      minBackoff: const Duration(milliseconds: 10),
    );
    addTearDown(client.stop);

    await client.run().timeout(const Duration(seconds: 5));

    expect(connections, 1);
  });

  test('sends an auth frame with the configured token immediately on connect', () async {
    final handler = TaskHandler(WorkspaceRoots(const []));
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 'secret-token',
      taskHandler: handler,
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final firstFrame = jsonDecode(await socket.first as String) as Map<String, dynamic>;
    expect(firstFrame['type'], 'auth');
    expect(firstFrame['token'], 'secret-token');
  });

  // Audit D3 (2026-11-30): a device token in its last week is renewed over the socket and saved.
  String jwtExpiringIn(Duration left) {
    String part(Object value) => base64Url.encode(utf8.encode(jsonEncode(value))).replaceAll('=', '');
    final exp = DateTime.now().toUtc().add(left).millisecondsSinceEpoch ~/ 1000;
    return '${part({'alg': 'HS256'})}.${part({'sub': 'u1', 'exp': exp})}.sig';
  }

  test('a token in its last week asks for a successor and saves the one it gets', () async {
    final old = jwtExpiringIn(const Duration(days: 3));
    final saved = <String>[];
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: old,
      taskHandler: TaskHandler(WorkspaceRoots(const [])),
      logger: (_) {},
    )..onTokenRenewed = saved.add;
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>);
    final received = <Map<String, dynamic>>[];
    final sub = frames.listen(received.add);
    addTearDown(sub.cancel);
    await _settle(() => received.length >= 3);
    expect(received.map((f) => f['type']), ['auth', 'hello', 'renew']);
    // The hello also says which release this is: '' and 0 for the source build under test.
    expect(received[1]['protocol'], HostAgentClient.protocolVersion);
    expect(received[1]['version'], '');
    expect(received[1]['build'], 0);

    socket.add(jsonEncode({'type': 'renewed', 'token': 'successor-token', 'expires_in': 2592000}));
    await _settle(() => saved.isNotEmpty);
    expect(saved, ['successor-token']);
    expect(client.authToken, 'successor-token');
  });

  test('a token with weeks left does not ask', () {
    expect(tokenExpiresWithin(jwtExpiringIn(const Duration(days: 20)), HostAgentClient.renewWithin), isFalse);
    expect(tokenExpiresWithin(jwtExpiringIn(const Duration(days: 6)), HostAgentClient.renewWithin), isTrue);
    expect(tokenExpiresWithin('opaque-token', HostAgentClient.renewWithin), isFalse);
  });

  // Audit D5 (2026-11-30): the daemon declares its protocol and what it enforces.
  test('says hello, with its protocol and capabilities, right after auth', () async {
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 'secret-token',
      taskHandler: TaskHandler(WorkspaceRoots(const [])),
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = await socket.take(2).map((m) => jsonDecode(m as String) as Map<String, dynamic>).toList();
    expect(frames.first['type'], 'auth');
    expect(frames.last['type'], 'hello');
    expect(frames.last['protocol'], HostAgentClient.protocolVersion);
    expect(frames.last['capabilities'], containsAll(['origin', 'confirmed', 'unknown_task', 'renew', 'search']));
  });

  test('answers a create_task call with a result frame carrying the same id', () async {
    final handler = TaskHandler(WorkspaceRoots(const []));
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: handler,
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)

    socket.add(jsonEncode({'type': 'call', 'id': 'abc123', 'method': 'create_task', 'params': {}}));
    final response = await frames.next;

    expect(response['type'], 'result');
    expect(response['id'], 'abc123');
    expect((response['result'] as Map)['task_id'], isNotEmpty);
  });

  test('a cancel frame for an in-flight call reaches the task handler (FSA-041)', () async {
    final handler = _RecordingHandler();
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: handler,
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);
    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)
    socket.add(jsonEncode({'type': 'cancel', 'id': 'abc123'}));
    await Future<void>.delayed(const Duration(milliseconds: 100));
    expect(handler.cancelled, ['abc123']);
  });

  test('answers an unknown method with an error frame rather than dropping the connection',
      () async {
    final handler = TaskHandler(WorkspaceRoots(const []));
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: handler,
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)

    socket.add(jsonEncode({'type': 'call', 'id': 'x1', 'method': 'delete_everything', 'params': {}}));
    final response = await frames.next;

    expect(response['type'], 'error');
    expect(response['id'], 'x1');
    expect(response['message'], contains('unknown method'));
  });

  test('a call for a path outside every granted root returns an error frame, not a crash',
      () async {
    final handler = TaskHandler(WorkspaceRoots(const []));
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: handler,
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)

    socket.add(jsonEncode({
      'type': 'call',
      'id': 'w1',
      'method': 'write_file',
      'params': {'path': '/etc/whatever', 'content': 'x'},
    }));
    final response = await frames.next;

    expect(response['type'], 'error');
    expect(response['id'], 'w1');
  });

  test('rename_file and delete_file are served over the wire and answer with a result frame',
      () async {
    final tempDir = Directory.systemTemp.createTempSync('aura_hostd_rpc_fileops_test_');
    addTearDown(() => tempDir.deleteSync(recursive: true));
    final roots = WorkspaceRoots(const []);
    roots.addRoot(tempDir.path, trusted: true);
    File('${roots.all.single.canonicalPath}/old.txt').writeAsStringSync('content');
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: TaskHandler(roots),
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)

    socket.add(jsonEncode({
      'type': 'call',
      'id': 'm1',
      'method': 'rename_file',
      'params': {'path': 'old.txt', 'new_path': 'new.txt'},
    }));
    final renamed = await frames.next;
    expect(renamed['type'], 'result');
    expect(renamed['id'], 'm1');
    expect(renamed['result'], {'renamed': 'old.txt', 'to': 'new.txt'});

    socket.add(jsonEncode({
      'type': 'call',
      'id': 'd1',
      'method': 'delete_file',
      'params': {'path': 'new.txt'},
    }));
    final deleted = await frames.next;
    expect(deleted['type'], 'result');
    expect(deleted['result'], {'deleted': 'new.txt'});
    expect(Directory(roots.all.single.canonicalPath).listSync(), isEmpty);
  });

  test('a refused command carries its policy code next to the English message', () async {
    final tempDir = Directory.systemTemp.createTempSync('aura_hostd_rpc_code_test_');
    addTearDown(() => tempDir.deleteSync(recursive: true));
    final roots = WorkspaceRoots(const [])..addRoot(tempDir.path);
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: TaskHandler(roots),
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)

    socket.add(jsonEncode({
      'type': 'call',
      'id': 'c1',
      'method': 'run',
      'params': {
        'command': ['sh', '-c', 'rm -rf /'],
        'cwd': roots.all.single.canonicalPath,
      },
    }));
    final response = await frames.next;

    expect(response['type'], 'error');
    expect(response['message'], contains('command refused'));
    expect(response['code'], HostdErrorCode.commandHardDenied);
  });

  test('a run call sends stream frames before the terminal result frame', () async {
    final tempDir = Directory.systemTemp.createTempSync('aura_hostd_rpc_stream_test_');
    addTearDown(() => tempDir.deleteSync(recursive: true));
    final roots = WorkspaceRoots(const []);
    roots.addRoot(tempDir.path, trusted: true);
    final handler = TaskHandler(roots);
    final client = HostAgentClient(
      wsUrl: server.wsUrl,
      authToken: 't',
      taskHandler: handler,
      logger: (_) {},
    );
    unawaited(client.run());
    addTearDown(client.stop);

    final socket = await server.clientSocket;
    final frames = StreamQueue(socket.map((m) => jsonDecode(m as String) as Map<String, dynamic>));
    await frames.next; // auth frame
    await frames.next; // hello frame (audit D5)

    socket.add(jsonEncode({
      'type': 'call',
      'id': 'r1',
      'method': 'run',
      'params': {
        'command': ['sh', '-c', 'echo one; echo two'],
        'timeout_s': 5.0,
      },
    }));

    final received = <Map<String, dynamic>>[];
    Map<String, dynamic> frame;
    do {
      frame = await frames.next;
      expect(frame['id'], 'r1');
      received.add(frame);
    } while (frame['type'] == 'stream');

    expect(received.last['type'], 'result');
    // At least one interim `stream` frame arrived before the terminal `result` -- the whole
    // point of this call shape over the plain single-shot one.
    expect(received.where((f) => f['type'] == 'stream'), isNotEmpty);
    final streamedStdout = received
        .where((f) => f['type'] == 'stream' && f['stream'] == 'stdout')
        .map((f) => f['data'] as String)
        .join();
    expect(streamedStdout, contains('one'));
    expect(streamedStdout, contains('two'));
    expect((received.last['result'] as Map)['exit_code'], 0);
  }, testOn: '!windows');

  group('pingInterval', () {
    // A live session that goes connect -> disconnect -> reconnect with no application traffic in
    // between (confirmed against a real deployment) is exactly the symptom of an idle WebSocket
    // getting silently dropped -- the JSON message protocol only flows when a tool call is
    // active, which can be minutes apart. `dart:io`'s WebSocket.pingInterval sends real
    // protocol-level ping frames on its own schedule regardless, which every conformant WS server
    // (including uvicorn's) answers with a pong transparently -- no backend change needed.
    test('defaults to 20 seconds', () {
      final handler = TaskHandler(WorkspaceRoots(const []));
      final client = HostAgentClient(
        wsUrl: server.wsUrl,
        authToken: 't',
        taskHandler: handler,
        logger: (_) {},
      );
      expect(client.pingInterval, const Duration(seconds: 20));
    });

    test('a custom interval reaches the actual connected socket, not just this class', () async {
      final handler = TaskHandler(WorkspaceRoots(const []));
      final client = HostAgentClient(
        wsUrl: server.wsUrl,
        authToken: 't',
        taskHandler: handler,
        logger: (_) {},
        pingInterval: const Duration(seconds: 7),
      );
      unawaited(client.run());
      addTearDown(client.stop);

      await server.clientSocket;
      await _settle(() => client.socketPingInterval != null);
      expect(client.socketPingInterval, const Duration(seconds: 7));
    });
  });

  group('isConnected', () {
    // `control_server.dart`'s `/status` reports this distinctly from "have a stored token" --
    // the daemon believing itself paired while its actual socket to the backend is down (mid
    // reconnect backoff after a drop) is exactly the bug this field exists to make visible.
    test('is false before the first connection attempt completes', () async {
      final handler = TaskHandler(WorkspaceRoots(const []));
      final client = HostAgentClient(
        wsUrl: server.wsUrl,
        authToken: 't',
        taskHandler: handler,
        logger: (_) {},
      );
      expect(client.isConnected, isFalse);
    });

    test('becomes true once the socket connects', () async {
      final handler = TaskHandler(WorkspaceRoots(const []));
      final client = HostAgentClient(
        wsUrl: server.wsUrl,
        authToken: 't',
        taskHandler: handler,
        logger: (_) {},
      );
      unawaited(client.run());
      addTearDown(client.stop);

      await server.clientSocket;
      // The socket future resolves on the server side the instant it accepts the upgrade,
      // slightly before the client's own `_isConnected = true` assignment runs -- give the
      // client's event loop turn a chance to catch up rather than asserting in the same tick.
      await _settle(() => client.isConnected);
      expect(client.isConnected, isTrue);
    });

    test('becomes false again once the server drops the connection', () async {
      final handler = TaskHandler(WorkspaceRoots(const []));
      final client = HostAgentClient(
        wsUrl: server.wsUrl,
        authToken: 't',
        taskHandler: handler,
        logger: (_) {},
        // A short max backoff so this test doesn't wait out the real 30s cap for the reconnect
        // attempt `run()` makes right after -- irrelevant to what this test asserts either way.
        maxBackoff: const Duration(milliseconds: 50),
      );
      unawaited(client.run());
      addTearDown(client.stop);

      final socket = await server.clientSocket;
      await _settle(() => client.isConnected);
      expect(client.isConnected, isTrue);

      await socket.close();
      await Future<void>.delayed(const Duration(milliseconds: 100));
      expect(client.isConnected, isFalse);
    });

    test('becomes false immediately when stop() is called', () async {
      final handler = TaskHandler(WorkspaceRoots(const []));
      final client = HostAgentClient(
        wsUrl: server.wsUrl,
        authToken: 't',
        taskHandler: handler,
        logger: (_) {},
      );
      unawaited(client.run());

      await server.clientSocket;
      await _settle(() => client.isConnected);
      expect(client.isConnected, isTrue);

      client.stop();
      expect(client.isConnected, isFalse);
    });
  });

  // INT-104: the backend closes with 4401 only for a credential it refuses; a failure of its own
  // (1011) or a missing registry (4503) is something to wait out, not a reason to unpair.
  for (final code in [1011, 4503, 1001]) {
    test('reconnects with backoff after close code $code, credentials still accepted (INT-104)',
        () async {
      var connections = 0;
      final reconnected = Completer<void>();
      final httpServer = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      addTearDown(() => httpServer.close(force: true));
      httpServer.listen((request) async {
        connections++;
        final socket = await WebSocketTransformer.upgrade(request);
        await _firstFrame(socket); // the auth frame
        if (connections < 3) {
          await socket.close(code);
        } else if (!reconnected.isCompleted) {
          reconnected.complete();
        }
      });
      final client = HostAgentClient(
        wsUrl: 'ws://127.0.0.1:${httpServer.port}/api/v3/host/agent',
        authToken: 't',
        taskHandler: TaskHandler(WorkspaceRoots(const [])),
        logger: (_) {},
        minBackoff: const Duration(milliseconds: 10),
      );
      unawaited(client.run());
      addTearDown(client.stop);

      await reconnected.future.timeout(const Duration(seconds: 5));
      expect(connections, 3);
      expect(client.credentialsRejected, isFalse);
      expect(client.isFinished, isFalse);
      expect(client.lastCloseCode, code);
    });
  }

  // F53: the auth frame carries the device token, so it is never sent in clear to another host.
  test('refuses to connect to a plain ws:// URL that is not loopback (F53)', () async {
    final logs = <String>[];
    final client = HostAgentClient(
      wsUrl: 'ws://a.example/api/v3/host/agent',
      authToken: 'secret-token',
      taskHandler: TaskHandler(WorkspaceRoots(const [])),
      logger: logs.add,
      minBackoff: const Duration(milliseconds: 10),
    );
    await client.run().timeout(const Duration(seconds: 5));
    expect(client.isFinished, isTrue);
    expect(client.isConnected, isFalse);
    expect(logs.join('\n'), contains('wss'));
    expect(logs.where((l) => l.startsWith('connecting')), isEmpty);
  });

  test('BackendConnection does not start a client for a stored insecure backend URL (F53)', () {
    final configDir = Directory.systemTemp.createTempSync('aura_hostd_rpc_f53_');
    addTearDown(() => configDir.deleteSync(recursive: true));
    final configStore = ConfigStore.forConfigDir(configDir)
      ..save(DaemonConfig(backendUrl: 'http://a.example', authToken: 'secret-token'));
    final workspaceStore = WorkspaceStore.forConfigDir(configDir);
    final logs = <String>[];
    var built = 0;
    final backend = BackendConnection(
      configStore: configStore,
      workspaceStore: workspaceStore,
      approvalQueue: ApprovalQueue(),
      isolatedTasks: IsolatedTaskRegistry(workspaceStore.live),
      logger: logs.add,
      clientFactory: ({required wsUrl, required authToken, required taskHandler}) {
        built++;
        return HostAgentClient(wsUrl: wsUrl, authToken: authToken, taskHandler: taskHandler);
      },
    );
    backend.startIfAuthenticated();
    expect(built, 0);
    expect(backend.isConnected, isFalse);
    expect(logs.join('\n'), contains('http://a.example'));
  });
}

/// Minimal single-subscriber "pull one at a time" wrapper -- avoids pulling in
/// `package:async` just for `StreamQueue` in a small test file.
class StreamQueue<T> {
  StreamQueue(Stream<T> source) : _iterator = StreamIterator(source);
  final StreamIterator<T> _iterator;

  Future<T> get next async {
    final hasNext = await _iterator.moveNext();
    if (!hasNext) {
      throw StateError('stream closed before the expected frame arrived');
    }
    return _iterator.current;
  }
}


class _RecordingHandler extends TaskHandler {
  _RecordingHandler() : super(WorkspaceRoots(const []));
  final List<String> cancelled = [];

  @override
  void cancel(String callId) {
    cancelled.add(callId);
    super.cancel(callId);
  }
}

/// A [Random] whose `nextDouble` is fixed, for the jitter tests.
class _FixedRandom implements Random {
  _FixedRandom(this.value);
  final double value;
  @override
  double nextDouble() => value;
  @override
  bool nextBool() => false;
  @override
  int nextInt(int max) => 0;
}
