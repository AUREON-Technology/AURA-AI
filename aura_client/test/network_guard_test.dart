// Pins test/flutter_test_config.dart's network guard: no test may reach a real server, and above
// all not production, which is the app's default backend. Plain `test()`s on purpose, since the
// widget-test binding replaces HttpOverrides with its own.

import 'dart:io';

import 'package:aura_client/core/config/config.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import 'support/network_guard.dart';

void main() {
  final blocked = throwsA(
    isA<http.ClientException>().having((e) => e.message, 'message', contains('NetworkGuard')),
  );

  test('every test file starts with the guard installed', () {
    expect(HttpOverrides.current, isA<NetworkGuard>());
  });

  test('the default backend is refused before a connection is made', () async {
    await expectLater(http.post(Uri.parse('${AppConfig.backendUrl}/api/v3/auth/nonce')), blocked);
  });

  test('plain http and bare addresses are refused too', () async {
    await expectLater(http.get(Uri.parse('http://example.com/')), blocked);
    await expectLater(http.get(Uri.parse('http://192.0.2.1/')), blocked);
  });

  test('a server on this machine still answers', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    addTearDown(() => server.close(force: true));
    server.listen((request) => request.response
      ..write('ok')
      ..close());

    expect(await http.read(Uri.parse('http://127.0.0.1:${server.port}/')), 'ok');
    expect(await http.read(Uri.parse('http://localhost:${server.port}/')), 'ok');
  });
}
