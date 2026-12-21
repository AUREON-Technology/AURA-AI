// Self-update (`aura_hostd update`): the signed GitHub Releases feed, the decision, and the swap
// of the binary on disk. The network is a fake `http.Client`; the binary is a file in a temp dir.
import 'dart:async';
import 'dart:convert';
import 'dart:ffi' show Abi;
import 'dart:io';

import 'package:aura_hostd/src/self_update.dart';
import 'package:aura_hostd/src/version.dart';
import 'package:crypto/crypto.dart' as crypto;
import 'package:cryptography/cryptography.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

const _feed = 'https://github.com/AUREON-Technology/AURA-AI/releases/download';
const _platform = 'linux-x64';

Map<String, dynamic> _manifest({
  int schema = 2,
  String kind = 'hostd',
  String version = '3.0.2',
  int build = 1300,
  String channel = 'stable',
  bool rollback = false,
  String url = 'https://github.com/AUREON-Technology/AURA-AI/releases/download/hostd-b1300/aura_hostd-linux-x64',
  String sha256 = '',
  int? size,
}) =>
    {
      'schema': schema,
      'kind': kind,
      'version': version,
      'build': build,
      'channel': channel,
      'commit': 'abc123',
      'rollback': rollback,
      'platforms': {
        _platform: {
          'url': url,
          'sha256': sha256.isEmpty ? 'a' * 64 : sha256,
          'size': ?size,
        },
      },
    };

class _Keys {
  _Keys(this.keyPair, this.publicKeyBase64);
  final SimpleKeyPair keyPair;
  final String publicKeyBase64;

  static Future<_Keys> generate() async {
    final keyPair = await Ed25519().newKeyPair();
    final public = await keyPair.extractPublicKey();
    return _Keys(keyPair, base64.encode(public.bytes));
  }

  Future<String> sign(List<int> bytes) async =>
      base64.encode((await Ed25519().sign(bytes, keyPair: keyPair)).bytes);
}

/// A fake feed: serves the manifest, its signature and one binary, and records every request.
class _Feed {
  _Feed({required this.manifestBytes, required this.signature, required this.binary});

  List<int> manifestBytes;
  String? signature;
  List<int> binary;
  String channel = 'stable';
  final requests = <Uri>[];

  http.Client get client => MockClient((request) async {
        requests.add(request.url);
        final path = request.url.path;
        if (path.endsWith('/channel-$channel/hostd-update.json')) return http.Response.bytes(manifestBytes, 200);
        if (path.endsWith('/channel-$channel/hostd-update.json.sig')) {
          return signature == null ? http.Response('', 404) : http.Response(signature!, 200);
        }
        if (path.endsWith('/aura_hostd-linux-x64')) return http.Response.bytes(binary, 200);
        return http.Response('', 404);
      });
}

void main() {
  group('platform key and feed URL', () {
    test('maps the published ABIs and nothing else', () {
      expect(hostdPlatformKey(Abi.windowsX64), 'windows-x64');
      expect(hostdPlatformKey(Abi.linuxX64), 'linux-x64');
      expect(hostdPlatformKey(Abi.macosArm64), 'macos-arm64');
      expect(hostdPlatformKey(Abi.macosX64), 'macos-x64');
      expect(hostdPlatformKey(Abi.linuxArm64), isNull);
      expect(hostdPlatformKey(Abi.windowsArm64), isNull);
    });

    test('the manifest lives under channel-<channel>, its signature at the same URL + .sig', () {
      final url = hostdManifestUrl('$_feed/', 'preview');
      expect(url.toString(), '$_feed/channel-preview/hostd-update.json');
      expect(hostdManifestSignatureUrl(url).toString(), '$_feed/channel-preview/hostd-update.json.sig');
    });
  });

  group('manifest parsing', () {
    test('reads a schema 2 hostd manifest', () {
      final m = HostdUpdateManifest.fromJson(_manifest(size: 10));
      expect(m.version, '3.0.2');
      expect(m.build, 1300);
      expect(m.channel, 'stable');
      expect(m.commit, 'abc123');
      expect(m.rollback, isFalse);
      expect(m.platforms[_platform]!.size, 10);
      expect(m.platforms[_platform]!.url.scheme, 'https');
    });

    test('refuses anything it would not act on safely', () {
      final bad = <String, Map<String, dynamic>>{
        'schema 1 (the desktop format)': _manifest(schema: 1),
        'kind desktop': _manifest(kind: 'desktop'),
        'plain http asset': _manifest(url: 'http://example.com/aura_hostd'),
        'file asset': _manifest(url: 'file:///tmp/aura_hostd'),
        'short hash': _manifest(sha256: 'abc'),
        'non-hex hash': _manifest(sha256: 'z' * 64),
        'build 0': _manifest(build: 0),
        'unknown channel': _manifest(channel: 'nightly'),
        'bad version': _manifest(version: 'latest'),
        'no platforms': {..._manifest(), 'platforms': <String, dynamic>{}},
        'bad size': {
          ..._manifest(),
          'platforms': {
            _platform: {'url': 'https://example.com/x', 'sha256': 'a' * 64, 'size': -1},
          },
        },
      };
      for (final entry in bad.entries) {
        expect(() => HostdUpdateManifest.fromJson(entry.value), throwsA(isA<UpdateFormatException>()),
            reason: entry.key);
      }
    });
  });

  group('signature', () {
    late _Keys keys;
    setUpAll(() async => keys = await _Keys.generate());

    test('a valid signature over the exact bytes verifies', () async {
      final bytes = utf8.encode(jsonEncode(_manifest()));
      await verifyManifestSignature(bytes, await keys.sign(bytes), keys.publicKeyBase64);
    });

    test('tampered bytes, another key, no key or a malformed signature are refused', () async {
      final bytes = utf8.encode(jsonEncode(_manifest()));
      final signature = await keys.sign(bytes);
      final other = await _Keys.generate();
      final tampered = utf8.encode(jsonEncode(_manifest(build: 9999)));
      for (final (b, s, k, why) in [
        (tampered, signature, keys.publicKeyBase64, 'tampered'),
        (bytes, signature, other.publicKeyBase64, 'other key'),
        (bytes, signature, '', 'no key'),
        (bytes, signature, base64.encode([1, 2, 3]), 'short key'),
        (bytes, 'not-base64!', keys.publicKeyBase64, 'malformed'),
        (bytes, base64.encode(List.filled(10, 0)), keys.publicKeyBase64, 'short signature'),
      ]) {
        await expectLater(verifyManifestSignature(b, s, k), throwsA(isA<UpdateSignatureException>()), reason: why);
      }
    });
  });

  group('decision', () {
    HostdUpdateManifest m({required int build, bool rollback = false}) =>
        HostdUpdateManifest.fromJson(_manifest(build: build, rollback: rollback));

    test('offers a newer build only', () {
      expect(decideHostdUpdate(1200, m(build: 1300), _platform)?.build, 1300);
      expect(decideHostdUpdate(1200, m(build: 1300), _platform)?.isRollback, isFalse);
      expect(decideHostdUpdate(1300, m(build: 1300), _platform), isNull);
      expect(decideHostdUpdate(1400, m(build: 1300), _platform), isNull);
    });

    test('an older build only when the channel was rolled back on purpose; never the same build', () {
      final back = decideHostdUpdate(1400, m(build: 1300, rollback: true), _platform);
      expect(back?.build, 1300);
      expect(back?.isRollback, isTrue);
      expect(decideHostdUpdate(1300, m(build: 1300, rollback: true), _platform), isNull);
      expect(decideHostdUpdate(1200, m(build: 1300, rollback: true), _platform)?.isRollback, isFalse);
    });

    test('nothing for a platform the manifest does not list', () {
      expect(decideHostdUpdate(1, m(build: 1300), 'windows-x64'), isNull);
    });
  });

  group('who may self-update', () {
    late Directory dir;
    setUp(() => dir = Directory.systemTemp.createTempSync('hostd_refusal_'));
    tearDown(() => dir.deleteSync(recursive: true));

    test('a standalone released binary may', () {
      expect(selfUpdateRefusal(executablePath: p.join(dir.path, 'aura_hostd'), build: 5), isNull);
    });

    test('one bundled next to the desktop app may not', () {
      for (final sibling in ['aura_client', 'aura_client.exe']) {
        final f = File(p.join(dir.path, sibling))..writeAsStringSync('');
        expect(selfUpdateRefusal(executablePath: p.join(dir.path, 'aura_hostd.exe'), build: 5),
            contains('desktop app updates it'), reason: sibling);
        f.deleteSync();
      }
    });

    test('`dart run` and source builds may not', () {
      expect(selfUpdateRefusal(executablePath: '/opt/dart-sdk/bin/dart', build: 5), contains('dart run'));
      expect(selfUpdateRefusal(executablePath: r'C:\dart\bin\dart.exe', build: 5), contains('dart run'));
      expect(selfUpdateRefusal(executablePath: p.join(dir.path, 'aura_hostd'), build: 0), contains('source build'));
    });

    test('this test process (run by the dart binary, build 0) is refused', () {
      expect(HostdSelfUpdater().refusal(), isNotNull);
      expect(kHostdBuild, 0);
      expect(versionLine(), 'aura_hostd source build');
      expect(versionLine(version: '3.0.1', build: 1234), 'aura_hostd 3.0.1 (build 1234)');
    });
  });

  group('aura_hostd update', () {
    late Directory dir;
    late String exe;
    late _Keys keys;
    late _Feed feed;
    final newBinary = utf8.encode('#!/bin/sh\necho new build\n');
    final lines = <String>[];
    final errors = <String>[];
    final savedChannels = <String>[];

    Future<void> publish({
      int build = 1300,
      bool rollback = false,
      String channel = 'stable',
      String? sha,
      int? size,
    }) async {
      final bytes = utf8.encode(jsonEncode(_manifest(
        build: build,
        rollback: rollback,
        channel: channel,
        sha256: sha ?? crypto.sha256.convert(newBinary).toString(),
        size: size ?? newBinary.length,
      )));
      feed
        ..manifestBytes = bytes
        ..signature = await keys.sign(bytes)
        ..channel = channel;
    }

    HostdSelfUpdater updater({int build = 1200, String? key, String? path}) => HostdSelfUpdater(
          client: feed.client,
          executablePath: path ?? exe,
          currentBuild: build,
          currentVersion: '3.0.1',
          feedBase: _feed,
          publicKey: key ?? keys.publicKeyBase64,
          platformKey: _platform,
        );

    Future<int> run(List<String> args, {HostdSelfUpdater? with_, String? saved}) => runUpdateCommand(
          args,
          savedChannel: saved,
          saveChannel: savedChannels.add,
          updater: with_ ?? updater(),
          out: lines.add,
          err: errors.add,
        );

    setUpAll(() async => keys = await _Keys.generate());

    setUp(() async {
      dir = Directory.systemTemp.createTempSync('hostd_update_');
      exe = p.join(dir.path, 'aura_hostd');
      File(exe).writeAsStringSync('old build');
      feed = _Feed(manifestBytes: const [], signature: null, binary: newBinary);
      await publish();
      lines.clear();
      errors.clear();
      savedChannels.clear();
    });
    tearDown(() => dir.deleteSync(recursive: true));

    test('downloads, checks and swaps in a newer build, keeping the old one as .old', () async {
      expect(await run([]), 0, reason: errors.join('\n'));
      expect(File(exe).readAsBytesSync(), newBinary);
      expect(File('$exe.old').readAsStringSync(), 'old build');
      expect(File('$exe.download').existsSync(), isFalse);
      expect(lines.last, contains('Restart the running daemon'));
      if (!Platform.isWindows) {
        expect(File(exe).statSync().mode & 0x49, 0x49, reason: 'executable for user, group and other');
      }
    });

    test('--rollback swaps .old back, and a second --rollback undoes it', () async {
      expect(await run([]), 0);
      expect(await run(['--rollback']), 0, reason: errors.join('\n'));
      expect(File(exe).readAsStringSync(), 'old build');
      expect(File('$exe.old').readAsBytesSync(), newBinary);
      expect(await run(['--rollback']), 0);
      expect(File(exe).readAsBytesSync(), newBinary);
    });

    test('--rollback with nothing to go back to fails and changes nothing', () async {
      expect(await run(['--rollback']), 1);
      expect(File(exe).readAsStringSync(), 'old build');
    });

    test('a second update replaces an earlier .old', () async {
      File('$exe.old').writeAsStringSync('ancient build');
      expect(await run([]), 0);
      expect(File('$exe.old').readAsStringSync(), 'old build');
    });

    test('a checksum mismatch deletes the download and keeps the running binary', () async {
      await publish(sha: 'b' * 64);
      expect(await run([]), 1);
      expect(errors.single, contains('checksum'));
      expect(File(exe).readAsStringSync(), 'old build');
      expect(File('$exe.download').existsSync(), isFalse);
      expect(File('$exe.old').existsSync(), isFalse);
    });

    test('a size mismatch is refused the same way', () async {
      await publish(size: newBinary.length - 1);
      expect(await run([]), 1);
      expect(File(exe).readAsStringSync(), 'old build');
      expect(File('$exe.download').existsSync(), isFalse);
    });

    test('--check says what it would do, exits 10 and touches nothing', () async {
      expect(await run(['--check']), kExitUpdateAvailable);
      expect(lines.single, contains('would update to 3.0.2 (build 1300)'));
      expect(File(exe).readAsStringSync(), 'old build');
      expect(feed.requests.where((u) => u.path.endsWith('aura_hostd-linux-x64')), isEmpty);
    });

    test('up to date exits 0 and downloads nothing', () async {
      expect(await run(['--check'], with_: updater(build: 1300)), 0);
      expect(await run([], with_: updater(build: 1300)), 0);
      expect(lines.last, contains('up to date'));
      expect(File(exe).readAsStringSync(), 'old build');
    });

    test('a rolled-back channel installs the older build', () async {
      await publish(build: 1100, rollback: true);
      expect(await run(['--check']), kExitUpdateAvailable);
      expect(lines.last, contains('would roll back to'));
      expect(await run([]), 0);
      expect(File(exe).readAsBytesSync(), newBinary);
    });

    test('--channel preview reads the preview feed and is saved', () async {
      await publish(channel: 'preview');
      expect(await run(['--channel', 'preview']), 0, reason: errors.join('\n'));
      expect(savedChannels, ['preview']);
      expect(feed.requests.first.path, endsWith('/channel-preview/hostd-update.json'));
      // A saved channel is used without the flag, and not saved again.
      savedChannels.clear();
      expect(await run(['--check'], with_: updater(build: 1300), saved: 'preview'), 0);
      expect(savedChannels, isEmpty);
    });

    test('a feed that serves another channel\'s manifest is refused', () async {
      final bytes = utf8.encode(jsonEncode(_manifest(channel: 'preview')));
      feed
        ..manifestBytes = bytes
        ..signature = await keys.sign(bytes);
      expect(await run([]), 1);
      expect(File(exe).readAsStringSync(), 'old build');
    });

    test('an unsigned or wrongly signed manifest is refused', () async {
      feed.signature = null;
      expect(await run([]), 1);
      final other = await _Keys.generate();
      feed.signature = await other.sign(feed.manifestBytes);
      expect(await run([]), 1);
      expect(File(exe).readAsStringSync(), 'old build');
    });

    test('no key in the build fails closed before any request', () async {
      expect(await run([], with_: updater(key: '')), 1);
      expect(errors.single, contains('no update signing key'));
      expect(feed.requests, isEmpty);
    });

    test('a daemon bundled with the desktop app refuses with exit 2 and no request', () async {
      File(p.join(dir.path, 'aura_client')).writeAsStringSync('');
      expect(await run(['--channel', 'preview']), kExitUpdateRefused);
      expect(errors.single, contains('desktop app updates it'));
      expect(feed.requests, isEmpty);
      expect(savedChannels, isEmpty, reason: 'nothing is saved for a refused binary');
      expect(await run(['--rollback']), kExitUpdateRefused);
    });

    test('a source build refuses with exit 2', () async {
      expect(await run([], with_: updater(build: 0)), kExitUpdateRefused);
      expect(errors.single, contains('source build'));
    });

    test('bad arguments exit 64', () async {
      expect(await run(['--channel', 'nightly']), 64);
      expect(await run(['--bogus']), 64);
      expect(await run(['--check', '--rollback']), 64);
    });
  });

  group('background check', () {
    test('is off for a source build', () {
      expect(startBackgroundUpdateCheck(channel: () => 'stable', log: (_) {}), isNull);
    });

    test('only logs what it finds; nothing is downloaded or replaced', () async {
      final keys = await _Keys.generate();
      final dir = Directory.systemTemp.createTempSync('hostd_bg_');
      addTearDown(() => dir.deleteSync(recursive: true));
      final exe = p.join(dir.path, 'aura_hostd');
      File(exe).writeAsStringSync('old build');
      final bytes = utf8.encode(jsonEncode(_manifest(build: 1300)));
      final feed = _Feed(manifestBytes: bytes, signature: await keys.sign(bytes), binary: const [1]);
      final logged = <String>[];
      final done = Completer<void>();
      final timer = startBackgroundUpdateCheck(
        channel: () => 'stable',
        log: (line) {
          logged.add(line);
          if (!done.isCompleted) done.complete();
        },
        makeUpdater: () => HostdSelfUpdater(
          client: feed.client,
          executablePath: exe,
          currentBuild: 1200,
          currentVersion: '3.0.1',
          feedBase: _feed,
          publicKey: keys.publicKeyBase64,
          platformKey: _platform,
        ),
        firstDelay: Duration.zero,
      );
      expect(timer, isNotNull);
      addTearDown(timer!.cancel);
      await done.future.timeout(const Duration(seconds: 5));
      expect(logged.single, startsWith('update available: build 1300'));
      expect(File(exe).readAsStringSync(), 'old build');
      expect(feed.requests.where((u) => u.path.endsWith('aura_hostd-linux-x64')), isEmpty);
    });
  });
}
