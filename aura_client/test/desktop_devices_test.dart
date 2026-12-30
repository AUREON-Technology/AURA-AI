import 'dart:convert';

import 'package:aura_client/core/auth/desktop_devices_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _twoDevices = {
  'devices': [
    {
      'device_id': 'd-laptop',
      'name': 'anas-laptop',
      'kind': 'app',
      'created_at': '2026-11-01T10:00:00+00:00',
      'current': true,
      'link_id': 'link-1',
    },
    {
      'device_id': 'd-build',
      'name': 'build-box',
      'kind': 'daemon',
      'created_at': '2026-10-20T09:00:00+00:00',
      'current': false,
    },
  ],
};

void main() {
  group('DesktopDevicesClient', () {
    test('list GETs /api/v3/auth/desktop/devices with the JWT and parses devices', () async {
      http.Request? recorded;
      final httpClient = MockClient((request) async {
        recorded = request;
        return http.Response(jsonEncode(_twoDevices), 200);
      });
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        desktopDevicesClientProvider.overrideWith((ref) => DesktopDevicesClient(ref, httpClient: httpClient)),
      ]);
      addTearDown(container.dispose);

      final devices = await container.read(desktopDevicesClientProvider).list();

      expect(recorded!.method, 'GET');
      expect(recorded!.url.path, '/api/v3/auth/desktop/devices');
      expect(recorded!.headers['Authorization'], 'Bearer jwt-test');
      expect(devices.map((d) => d.deviceId), ['d-laptop', 'd-build']);
      expect(devices.first.current, isTrue);
      expect(devices.first.kind, 'app');
      expect(devices.last.createdAt, isNotNull);
      expect(devices.map((d) => d.linkId), ['link-1', null]);
    });

    test('revoke POSTs the device id and throws on a non-200', () async {
      http.Request? recorded;
      var status = 200;
      final httpClient = MockClient((request) async {
        recorded = request;
        return http.Response(status == 200 ? '{"status":"revoked"}' : '{}', status);
      });
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        desktopDevicesClientProvider.overrideWith((ref) => DesktopDevicesClient(ref, httpClient: httpClient)),
      ]);
      addTearDown(container.dispose);

      await container.read(desktopDevicesClientProvider).revoke('d-build');
      expect(recorded!.method, 'POST');
      expect(recorded!.url.path, '/api/v3/auth/desktop/devices/revoke');
      expect(jsonDecode(recorded!.body), {'device_id': 'd-build'});

      status = 404;
      await expectLater(
        container.read(desktopDevicesClientProvider).revoke('nope'),
        throwsA(isA<http.ClientException>()),
      );
    });
  });
}
