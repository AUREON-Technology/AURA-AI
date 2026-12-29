import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';

/// What `POST /api/v3/push/devices` answers (ADR-060).
class PushRegistration {
  const PushRegistration({required this.registered, required this.delivering});

  final bool registered;

  /// Whether the server can actually send pushes. False means the token is stored and waits: the
  /// operator has not switched push on, so nothing will arrive yet.
  final bool delivering;
}

/// What became of a test alert (`POST /api/v3/push/devices/{id}/test`).
enum PushTestResult {
  sent,

  /// This AURA server is not sending alerts yet.
  off,

  /// The server no longer knows this install; registering again fixes it.
  notRegistered,

  /// One was sent a moment ago.
  tooSoon,
  failed,
}

/// Registers this install's push token with the gateway so it can nudge the phone. The notification
/// carries no content; the app fetches what it is about over the authenticated API once opened. The
/// token comes from `PushTokenSource`.
class PushRegistrationClient {
  PushRegistrationClient(this._api);

  final AuraApiClient _api;

  Future<PushRegistration> register({
    required String deviceId,
    required String token,
    required String platform,
  }) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/push/devices',
      body: {'device_id': deviceId, 'token': token, 'platform': platform},
    );
    return PushRegistration(
      registered: decoded['registered'] == true,
      delivering: decoded['delivering'] == true,
    );
  }

  /// Stop pushes to this install (sign-out). Idempotent on the server.
  Future<bool> unregister(String deviceId) async {
    final decoded = await _api.json(
      method: 'DELETE',
      path: '/api/v3/push/devices/${Uri.encodeComponent(deviceId)}',
    );
    return decoded['removed'] == true;
  }

  /// Asks the server to send one alert to this install, and to no other.
  Future<PushTestResult> sendTest(String deviceId) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/push/devices/${Uri.encodeComponent(deviceId)}/test',
    );
    return switch (decoded['status']) {
      'sent' => PushTestResult.sent,
      'off' => PushTestResult.off,
      'not_registered' => PushTestResult.notRegistered,
      'too_soon' => PushTestResult.tooSoon,
      _ => PushTestResult.failed,
    };
  }
}

final pushRegistrationClientProvider = Provider<PushRegistrationClient>(
  (ref) => PushRegistrationClient(ref.read(auraApiClientProvider)),
);
