// The daemon's config.json: the backend URL, the device token and (WP8, D-10b) whether this
// computer may be driven from the phone or the web. Exercised against a real file on disk.
import 'dart:convert';
import 'dart:io';

import 'package:aura_hostd/src/config.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

void main() {
  late Directory configDir;
  late ConfigStore store;
  late File file;

  setUp(() {
    configDir = Directory.systemTemp.createTempSync('aura_hostd_config_test_');
    store = ConfigStore.forConfigDir(configDir);
    file = File(p.join(configDir.path, 'config.json'));
  });

  tearDown(() => configDir.deleteSync(recursive: true));

  group('update_channel (self-update)', () {
    test('is unset by default, and only stable or preview is read back', () {
      expect(store.load().updateChannel, isNull);
      for (final value in <Object?>['beta', 1, true, null, '']) {
        file.writeAsStringSync(jsonEncode({'backend_url': 'https://a.example', 'update_channel': value}));
        expect(store.load().updateChannel, isNull, reason: '$value');
      }
    });

    test('saveUpdateChannel keeps the pairing and every other setting, and survives re-pairing', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 't', remoteControl: true));
      store.saveUpdateChannel('preview');
      final loaded = store.load();
      expect(loaded.updateChannel, 'preview');
      expect(loaded.authToken, 't');
      expect(loaded.remoteControl, isTrue);
      store.saveCredentials(backendUrl: 'https://b.example', authToken: 'new');
      expect(store.load().updateChannel, 'preview');
    });

    test('an unreadable config.json is not replaced by choosing a channel', () {
      file.writeAsStringSync('{not json');
      expect(() => store.saveUpdateChannel('preview'), throwsA(anything));
      expect(file.readAsStringSync(), '{not json');
    });
  });

  group('remote_terminal (decision D2, spec 12-04 O8)', () {
    test('is off by default and when the key is absent or not a JSON true', () {
      expect(store.load().remoteTerminal, isFalse);
      file.writeAsStringSync(jsonEncode({'backend_url': 'https://a.example'}));
      expect(store.remoteTerminalEnabled(), isFalse);
      for (final value in <Object?>['true', 1, 'yes', null]) {
        file.writeAsStringSync(jsonEncode({'backend_url': 'https://a.example', 'remote_terminal': value}));
        expect(store.remoteTerminalEnabled(), isFalse, reason: '$value');
      }
    });

    test('persists per computer, independent of remote_control, and survives re-pairing', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 't', remoteTerminal: true));
      expect(store.remoteTerminalEnabled(), isTrue);
      expect(store.remoteControlEnabled(), isFalse);
      store.saveCredentials(backendUrl: 'https://b.example', authToken: 'new');
      expect(store.remoteTerminalEnabled(), isTrue);
    });

    test('an unreadable file counts as off', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 't', remoteTerminal: true));
      file.writeAsStringSync('{"remote_terminal": tru');
      expect(store.remoteTerminalEnabled(), isFalse);
    });
  });

  group('remote_control (WP8, D-10b)', () {
    test('is off when there is no config file at all', () {
      expect(store.load().remoteControl, isFalse);
      expect(store.remoteControlEnabled(), isFalse);
    });

    test('is off when an existing config.json has no remote_control key (older daemon)', () {
      file.writeAsStringSync(jsonEncode({'backend_url': 'https://a.example', 'auth_token': 't'}));
      expect(store.load().remoteControl, isFalse);
      expect(store.remoteControlEnabled(), isFalse);
    });

    test('is off for anything but a JSON true', () {
      for (final value in ['true', 1, 'yes', null]) {
        file.writeAsStringSync(jsonEncode({'backend_url': 'https://a.example', 'remote_control': value}));
        expect(store.load().remoteControl, isFalse, reason: '$value');
      }
    });

    test('round-trips through the file', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 't', remoteControl: true));
      final raw = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
      expect(raw['remote_control'], isTrue);
      expect(store.load().remoteControl, isTrue);
      expect(store.remoteControlEnabled(), isTrue);
    });

    test('an unreadable config.json counts as off, never as on (fail closed)', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 't', remoteControl: true));
      file.writeAsStringSync('{"remote_control": tru');
      expect(store.remoteControlEnabled(), isFalse);
    });

    test('copyWith changes only what it names', () {
      final base = DaemonConfig(backendUrl: 'https://a.example', authToken: 't', remoteControl: true);
      final repaired = base.copyWith(authToken: 'new');
      expect(repaired.backendUrl, 'https://a.example');
      expect(repaired.authToken, 'new');
      expect(repaired.remoteControl, isTrue);
      expect(base.copyWith(remoteControl: false).authToken, 't');
    });

    test('saving new credentials keeps the remote control choice made on this computer', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 'old', remoteControl: true));
      store.saveCredentials(backendUrl: 'https://b.example', authToken: 'new');
      final loaded = store.load();
      expect(loaded.backendUrl, 'https://b.example');
      expect(loaded.authToken, 'new');
      expect(loaded.remoteControl, isTrue);
    });

    test('config.json stays readable by the owner only after a remote_control change', () {
      store.save(DaemonConfig(backendUrl: 'https://a.example', authToken: 't'));
      store.save(store.load().copyWith(remoteControl: true));
      final mode = file.statSync().mode & 0x1FF;
      expect(mode, 0x180, reason: 'expected 0600, got ${mode.toRadixString(8)}');
    }, testOn: '!windows');
  });

  // F53: the device token travels on the connection to this URL, so plain http/ws is only ever
  // allowed to this machine itself.
  group('backend URL (F53)', () {
    test('https and wss are accepted for any host', () {
      for (final url in ['https://a.example', 'https://a.example:8443/', 'wss://a.example']) {
        expect(requireSecureBackendUrl(url), url, reason: url);
      }
    });

    test('http and ws are accepted only for a loopback host', () {
      for (final url in [
        'http://localhost:8000',
        'http://LOCALHOST',
        'http://127.0.0.1:8000',
        'http://127.4.5.6',
        'http://[::1]:8000',
        'ws://localhost:8000',
      ]) {
        expect(requireSecureBackendUrl(url), url, reason: url);
      }
    });

    test('anything else is refused with a clear reason', () {
      for (final url in [
        'http://a.example',
        'ws://a.example',
        'http://10.0.0.5:8000',
        'http://192.168.1.2',
        'http://localhost.attacker.example',
        'http://127.0.0.1.attacker.example',
        'ftp://a.example',
        'a.example',
        'https://',
        '',
      ]) {
        expect(
          () => requireSecureBackendUrl(url),
          throwsA(isA<InvalidBackendUrlError>()
              .having((e) => e.message, 'message', contains('https'))),
          reason: url,
        );
      }
    });

    test('the WebSocket URL keeps TLS and refuses a plain remote one', () {
      expect(DaemonConfig(backendUrl: 'https://a.example', authToken: 't').hostAgentWsUrl,
          'wss://a.example/api/v3/host/agent');
      expect(DaemonConfig(backendUrl: 'wss://a.example', authToken: 't').hostAgentWsUrl,
          'wss://a.example/api/v3/host/agent');
      expect(DaemonConfig(backendUrl: 'http://127.0.0.1:8000', authToken: 't').hostAgentWsUrl,
          'ws://127.0.0.1:8000/api/v3/host/agent');
      expect(() => DaemonConfig(backendUrl: 'http://a.example', authToken: 't').hostAgentWsUrl,
          throwsA(isA<InvalidBackendUrlError>()));
    });
  });

  // Audit D1 (2026-11-30): the app routes a turn to this computer by the device token's claim.
  group('deviceIdFromToken', () {
    String token(Map<String, Object?> claims) {
      String part(Object value) => base64Url.encode(utf8.encode(jsonEncode(value))).replaceAll('=', '');
      return '${part({'alg': 'HS256'})}.${part(claims)}.signature';
    }

    test('reads the device_id claim', () {
      expect(deviceIdFromToken(token({'sub': 'u1', 'device_id': 'dev-laptop'})), 'dev-laptop');
    });

    test('is null for no token, a token without the claim, or a malformed one', () {
      expect(deviceIdFromToken(null), isNull);
      expect(deviceIdFromToken(token({'sub': 'u1'})), isNull);
      expect(deviceIdFromToken('not-a-jwt'), isNull);
      expect(deviceIdFromToken('a.%%%.c'), isNull);
    });
  });

  // Audit D8 (2026-11-30): truncate-then-write could leave config.json empty after a crash,
  // losing the pairing token and the folder grants.
  group('writeFileAtomically', () {
    late Directory dir;
    setUp(() => dir = Directory.systemTemp.createTempSync('hostd_atomic'));
    tearDown(() => dir.deleteSync(recursive: true));

    test('replaces the content and leaves no temporary file behind', () {
      final file = File(p.join(dir.path, 'config.json'))..writeAsStringSync('old');
      writeFileAtomically(file, 'new');
      expect(file.readAsStringSync(), 'new');
      expect(dir.listSync().map((e) => p.basename(e.path)), ['config.json']);
    });

    test('a write that fails leaves the old content intact', () {
      final file = File(p.join(dir.path, 'config.json'))..writeAsStringSync('old');
      // A directory where the temporary file would go makes the write fail.
      Directory('${file.path}.tmp-$pid').createSync();
      expect(() => writeFileAtomically(file, 'new'), throwsA(isA<FileSystemException>()));
      expect(file.readAsStringSync(), 'old');
    });

    test('a private file is owner-only', () {
      final file = File(p.join(dir.path, 'config.json'));
      writePrivateFile(file, 'secret');
      expect(file.statSync().mode & 0x1FF, 0x180);
    }, testOn: '!windows');
  });
}

