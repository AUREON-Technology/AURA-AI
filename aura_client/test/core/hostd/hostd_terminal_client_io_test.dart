// Exercises HostdTerminalClient against a real local WebSocket server standing in for
// aura_hostd's `/terminal` route (terminal_session_manager.dart) -- same frame shapes that file
// sends. Imports hostd_terminal_client_io.dart directly for the same reason
// hostd_control_client_io_test.dart imports its VM-only counterpart directly.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:aura_client/core/hostd/hostd_control_client_io.dart' show HostdControlEndpoint;
import 'package:aura_client/core/hostd/hostd_terminal_client_io.dart';
import 'package:flutter_test/flutter_test.dart';

/// Stands in for aura_hostd's `/terminal` WebSocket route. `sendFrames` runs once a client
/// connects; the server closes the socket right after sending everything it returns, mirroring
/// `terminal_session_manager.dart` sending an `error` frame and immediately closing for an
/// untrusted/ungranted root.
class _FakeTerminalServer {
  _FakeTerminalServer._(this._httpServer);

  final HttpServer _httpServer;

  static Future<_FakeTerminalServer> start({
    required List<Map<String, dynamic>> Function() frames,
  }) async {
    final httpServer = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    unawaited(() async {
      await for (final request in httpServer) {
        final socket = await WebSocketTransformer.upgrade(request);
        for (final frame in frames()) {
          socket.add(jsonEncode(frame));
        }
        await socket.close();
      }
    }());
    return _FakeTerminalServer._(httpServer);
  }

  int get port => _httpServer.port;

  Future<void> close() => _httpServer.close(force: true);
}

void main() {
  test('an error frame followed by the server closing does not emit a synthetic exit code',
      () async {
    final server = await _FakeTerminalServer.start(
      frames: () => [
        {'type': 'error', 'message': 'workspace is not trusted -- run `aura_hostd trust` first'},
      ],
    );
    addTearDown(server.close);
    final client = HostdTerminalClient(
      discoverEndpoint: () async => HostdControlEndpoint(port: server.port, token: 't'),
    );

    final errors = <String>[];
    final exitCodes = <int>[];
    client.errors.listen(errors.add);
    client.exitCode.listen(exitCodes.add);

    await client.connect(rootPath: '/some/path', cols: 80, rows: 24);
    // Give the fake server's frames + the socket close time to arrive and be processed.
    await Future<void>.delayed(const Duration(milliseconds: 200));

    expect(errors, ['workspace is not trusted -- run `aura_hostd trust` first']);
    expect(exitCodes, isEmpty);

    await client.dispose();
  });

  test('a real exited frame is not followed by a synthetic exit code', () async {
    final server = await _FakeTerminalServer.start(
      frames: () => [
        {'type': 'exited', 'exit_code': 0},
      ],
    );
    addTearDown(server.close);
    final client = HostdTerminalClient(
      discoverEndpoint: () async => HostdControlEndpoint(port: server.port, token: 't'),
    );

    final exitCodes = <int>[];
    client.exitCode.listen(exitCodes.add);

    await client.connect(rootPath: '/some/path', cols: 80, rows: 24);
    await Future<void>.delayed(const Duration(milliseconds: 200));

    expect(exitCodes, [0]);

    await client.dispose();
  });

  test('the socket closing with no prior outcome frame still emits a synthetic exit code -1',
      () async {
    final server = await _FakeTerminalServer.start(frames: () => const []);
    addTearDown(server.close);
    final client = HostdTerminalClient(
      discoverEndpoint: () async => HostdControlEndpoint(port: server.port, token: 't'),
    );

    final exitCodes = <int>[];
    client.exitCode.listen(exitCodes.add);

    await client.connect(rootPath: '/some/path', cols: 80, rows: 24);
    await Future<void>.delayed(const Duration(milliseconds: 200));

    expect(exitCodes, [-1]);

    await client.dispose();
  });

  group('daemon not running', () {
    test('says what to do next: start it, then Restart (not just that it is down)', () async {
      final client = HostdTerminalClient(discoverEndpoint: () async => null);

      await expectLater(
        client.connect(rootPath: '/r', cols: 80, rows: 24),
        throwsA(isA<HostdTerminalUnavailable>().having(
          (e) => e.message,
          'message',
          allOf(contains('not running'), contains('File access panel'), contains('Restart')),
        )),
      );
      await client.dispose();
    });
  });

  group('size handshake (G-06)', () {
    // Records every frame the client sends, in order, and answers `start` like the daemon does.
    Future<(_Recorder, HostdTerminalClient)> connectedTo({required void Function(HostdTerminalClient) before}) async {
      final recorder = await _Recorder.start();
      addTearDown(recorder.close);
      final client = HostdTerminalClient(
        discoverEndpoint: () async => HostdControlEndpoint(port: recorder.port, token: 't'),
      );
      addTearDown(client.dispose);
      before(client);
      await client.connect(rootPath: '/p', cols: 80, rows: 24);
      await Future<void>.delayed(const Duration(milliseconds: 300));
      return (recorder, client);
    }

    test('a resize made before the connection exists is sent right after the start frame', () async {
      final (recorder, _) = await connectedTo(before: (c) => c.resize(120, 40));

      expect(recorder.frames, [
        {'type': 'start', 'cols': 80, 'rows': 24},
        {'type': 'resize', 'cols': 120, 'rows': 40},
      ]);
    });

    test('with no earlier resize, only the start frame is sent', () async {
      final (recorder, _) = await connectedTo(before: (_) {});

      expect(recorder.frames, [
        {'type': 'start', 'cols': 80, 'rows': 24},
      ]);
    });

    test('the latest of several early resizes wins, and one equal to the start size is not repeated', () async {
      final (early, _) = await connectedTo(before: (c) {
        c.resize(100, 30);
        c.resize(132, 43);
      });
      expect(early.frames.last, {'type': 'resize', 'cols': 132, 'rows': 43});
      expect(early.frames.where((f) => f['type'] == 'resize'), hasLength(1));

      final (same, _) = await connectedTo(before: (c) => c.resize(80, 24));
      expect(same.frames, [
        {'type': 'start', 'cols': 80, 'rows': 24},
      ]);
    });
  });
}

/// A `/terminal` server that keeps every JSON frame it receives, in arrival order.
class _Recorder {
  _Recorder._(this._http);

  final HttpServer _http;
  final List<Map<String, dynamic>> frames = [];

  static Future<_Recorder> start() async {
    final http = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final recorder = _Recorder._(http);
    unawaited(() async {
      await for (final request in http) {
        final socket = await WebSocketTransformer.upgrade(request);
        socket.listen((data) {
          if (data is String) recorder.frames.add(jsonDecode(data) as Map<String, dynamic>);
        });
      }
    }());
    return recorder;
  }

  int get port => _http.port;

  Future<void> close() => _http.close(force: true);
}
