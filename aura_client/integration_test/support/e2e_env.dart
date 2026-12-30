/// What a Desktop IDE end-to-end run needs from the outside: a sandbox, a real `aura_hostd`, a
/// stand-in for the backend's side of the daemon socket, and a workspace folder on disk.
///
/// Run through `scripts/e2e_desktop_ide.ps1`, which sets all of it up. The app under test is the
/// real one, so without the sandbox it would read and write the person's own AURA profile --
/// [requireSandbox] refuses to start in that case.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_operator_secret.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider_platform_interface/path_provider_platform_interface.dart';

const sandboxRoot = String.fromEnvironment('E2E_SANDBOX');
const hostdExecutable = String.fromEnvironment('E2E_HOSTD_EXE');
const backendPort = int.fromEnvironment('E2E_BACKEND_PORT', defaultValue: 47653);

String get artifactsDir => p.join(sandboxRoot, 'artifacts');

/// The running daemon's operator secret. Ending an app (`IdeRobot.shutDown`) clears the app's
/// copy, so each launch takes it from here again.
String? e2eOperatorSecret;

/// The daemon's config dir, and so the app's, comes from `APPDATA`.
void requireSandbox() {
  final appData = Platform.environment['APPDATA'] ?? '';
  if (sandboxRoot.isEmpty || hostdExecutable.isEmpty || !p.isWithin(sandboxRoot, appData)) {
    throw StateError(
      'Refusing to run: APPDATA ("$appData") is not inside E2E_SANDBOX ("$sandboxRoot"). '
      'Run scripts/e2e_desktop_ide.ps1, which isolates the run from your own AURA profile.',
    );
  }
}

/// Sends the app's database, support files and encryption key backup into one test's folder.
class SandboxPaths extends PathProviderPlatform {
  SandboxPaths(this.root);

  final String root;

  String _dir(String name) => (Directory(p.join(root, name))..createSync(recursive: true)).path;

  @override
  Future<String?> getApplicationDocumentsPath() async => _dir('documents');

  @override
  Future<String?> getApplicationSupportPath() async => _dir('support');

  @override
  Future<String?> getApplicationCachePath() async => _dir('cache');

  @override
  Future<String?> getTemporaryPath() async => _dir('temp');

  @override
  Future<String?> getDownloadsPath() async => _dir('downloads');
}

/// A real `aura_hostd`, "paired" with [FakeBackend] by a made-up device token.
class Hostd {
  Process? _process;

  File get _controlFile => File(p.join(Platform.environment['APPDATA']!, 'aura_hostd', 'control.json'));

  HostdControlClient client() {
    HostdOperatorSecret.set(e2eOperatorSecret);
    return HostdControlClient();
  }

  Future<void> start() async {
    final auth = await Process.run(
      hostdExecutable,
      ['auth', 'set-token', 'e2e-device-token', '--backend-url', 'http://127.0.0.1:$backendPort'],
    );
    if (auth.exitCode != 0) throw StateError('aura_hostd auth failed: ${auth.stderr}');
    if (_controlFile.existsSync()) _controlFile.deleteSync();

    final process = await Process.start(hostdExecutable, ['run']);
    _process = process;
    Directory(artifactsDir).createSync(recursive: true);
    final log = File(p.join(artifactsDir, 'hostd.log'));
    // OD-5: grants and approvals need the secret the daemon prints once, to whoever started it.
    // The harness starts it, so the harness hands it to the app, as HostdSupervisor would.
    for (final stream in [process.stdout, process.stderr]) {
      stream.transform(const Utf8Decoder(allowMalformed: true)).transform(const LineSplitter()).listen((line) {
        if (line.startsWith(hostdOperatorSecretLinePrefix)) {
          e2eOperatorSecret = line.substring(hostdOperatorSecretLinePrefix.length).trim();
          HostdOperatorSecret.set(e2eOperatorSecret);
          return;
        }
        log.writeAsStringSync('$line\n', mode: FileMode.append);
      });
    }

    final deadline = DateTime.now().add(const Duration(seconds: 20));
    while (DateTime.now().isBefore(deadline)) {
      if (_controlFile.existsSync()) {
        try {
          await client().status();
          return;
        } catch (_) {
          // The file is written before the server is ready for requests.
        }
      }
      await Future<void>.delayed(const Duration(milliseconds: 100));
    }
    throw StateError('aura_hostd did not start; see ${log.path}');
  }

  Future<void> stop() async {
    final process = _process;
    if (process == null) return;
    _process = null;
    try {
      await client().shutdown();
      await process.exitCode.timeout(const Duration(seconds: 10));
    } catch (_) {
      process.kill();
      await process.exitCode;
    }
  }

  /// Ends the daemon the way a crash would: no goodbye, `control.json` left behind.
  Future<void> kill() async {
    final process = _process;
    _process = null;
    process?.kill();
    await process?.exitCode;
  }

  Future<List<String>> grantedRoots() async =>
      [for (final root in await client().roots()) root['path'] as String];

  Future<void> revokeAll() async {
    for (final path in await grantedRoots()) {
      await client().revokeRoot(path);
    }
  }
}

/// The server end of `/api/v3/host/agent`: it sends the daemon the same `call` frames the backend
/// would for an Engineer turn. Every HTTP request from the app is answered 404.
class FakeBackend {
  HttpServer? _server;
  WebSocket? _agent;
  var _nextId = 0;
  final _pending = <String, Completer<Map<String, dynamic>>>{};

  Future<void> start() async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, backendPort);
    _server = server;
    server.listen((request) async {
      if (request.uri.path == '/api/v3/host/agent' && WebSocketTransformer.isUpgradeRequest(request)) {
        final socket = await WebSocketTransformer.upgrade(request);
        _agent = socket;
        socket.listen(
          _onFrame,
          onDone: () {
            if (identical(_agent, socket)) _agent = null;
          },
        );
        return;
      }
      request.response.statusCode = HttpStatus.notFound;
      await request.response.close();
    });
  }

  bool get agentConnected => _agent != null;

  void _onFrame(dynamic message) {
    final frame = jsonDecode(message as String) as Map<String, dynamic>;
    if (frame['type'] == 'result' || frame['type'] == 'error') {
      _pending.remove('${frame['id']}')?.complete(frame);
    }
  }

  /// The daemon's reply frame: `{"type": "result", "result": ...}` or `{"type": "error", ...}`.
  Future<Map<String, dynamic>> call(String method, Map<String, Object?> params) {
    final agent = _agent;
    if (agent == null) throw StateError('no daemon is connected to the fake backend');
    final id = 'e2e-${_nextId++}';
    final reply = Completer<Map<String, dynamic>>();
    _pending[id] = reply;
    agent.add(jsonEncode({'type': 'call', 'id': id, 'method': method, 'params': params}));
    return reply.future.timeout(const Duration(seconds: 60));
  }

  Future<void> stop() async {
    await _agent?.close();
    await _server?.close(force: true);
  }
}

/// A small git repository to open in the IDE.
class Workspace {
  Workspace._(this.path);

  /// Spelled the way Windows' folder dialog would give it: resolved, with backslashes.
  final String path;

  static Future<Workspace> create(String parent) async {
    final dir = Directory(p.join(parent, 'project'))..createSync(recursive: true);
    final workspace = Workspace._(dir.resolveSymbolicLinksSync());
    workspace.write('README.md', '# e2e project\n');
    workspace.write(p.join('src', 'helper.txt'), 'nested file\n');
    await workspace.git(['init', '-b', 'main']);
    await workspace.git(['add', '.']);
    await workspace.git(['commit', '-m', 'initial commit']);
    return workspace;
  }

  File file(String relative) => File(p.join(path, relative));

  String read(String relative) => file(relative).readAsStringSync();

  void write(String relative, String content) {
    file(relative).parent.createSync(recursive: true);
    file(relative).writeAsStringSync(content);
  }

  Future<String> git(List<String> args) async {
    final result = await Process.run('git', args, workingDirectory: path);
    if (result.exitCode != 0) throw StateError('git ${args.join(' ')}: ${result.stderr}');
    return (result.stdout as String).trim();
  }
}
