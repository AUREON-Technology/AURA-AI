import 'dart:convert';

import 'package:aura_client/core/platform/device_timezone.dart';
import 'package:aura_client/core/security/device_validation_service.dart';
import 'package:aura_client/core/security/hardware_attestation_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

// Every request tells the backend the user's own timezone (X-Client-Timezone), not only the
// insights call. The assistant's calendar, task and finance tools read a time written without an
// offset in that zone and show instants back in it (audit AG-002); without the header on a chat
// turn they fall back to UTC and an event booked for "14:30" lands three hours off in Riyadh.

class _FakeAttestationClient implements HardwareAttestationClient {
  @override
  Future<String?> requestToken({String? nonce}) async => 'header.payload.signature';
}

http.Client _fakeNonceClient() => MockClient((request) async {
      if (request.url.path.endsWith('/auth/nonce')) {
        return http.Response(jsonEncode({'nonce': 'n-1'}), 200);
      }
      return http.Response('not found', 404);
    });

Future<Map<String, String>> _headers() => DeviceValidationService.getAttestationHeaders(
      debugMode: true,
      platform: 'android',
      backendUrl: 'https://aureon-ai.tech',
      client: _FakeAttestationClient(),
      httpClient: _fakeNonceClient(),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final realLookup = ClientTimezone.lookup;
  setUp(() {
    ClientTimezone.clearCache();
    DeviceValidationService.clearCache();
  });
  tearDown(() {
    ClientTimezone.lookup = realLookup;
    ClientTimezone.clearCache();
    DeviceValidationService.clearCache();
  });

  test('the header name is the one the backend reads', () {
    expect(clientTimezoneHeader, 'X-Client-Timezone');
  });

  test('rides the headers every API client sends, chat and sign-in included', () async {
    ClientTimezone.lookup = () async => 'Asia/Riyadh';
    final headers = await _headers();
    expect(headers[clientTimezoneHeader], 'Asia/Riyadh');
  });

  test('is left out when the platform cannot say, rather than sent empty', () async {
    ClientTimezone.lookup = () async => null;
    final headers = await _headers();
    expect(headers.containsKey(clientTimezoneHeader), isFalse);
  });

  test('is asked once, not on every request', () async {
    var calls = 0;
    ClientTimezone.lookup = () async {
      calls++;
      return 'Asia/Riyadh';
    };
    await _headers();
    await _headers();
    await _headers();
    expect(calls, 1);
  });

  test('is asked again after the cache is cleared (the user travelled)', () async {
    var zone = 'Asia/Riyadh';
    ClientTimezone.lookup = () async => zone;
    expect((await _headers())[clientTimezoneHeader], 'Asia/Riyadh');

    zone = 'America/New_York';
    ClientTimezone.clearCache();
    expect((await _headers())[clientTimezoneHeader], 'America/New_York');
  });

  test('a lookup that throws never breaks the request', () async {
    ClientTimezone.lookup = () async => throw StateError('plugin missing');
    final headers = await _headers();
    expect(headers.containsKey(clientTimezoneHeader), isFalse);
    expect(headers['X-Device-Platform'], 'android');
  });
}
