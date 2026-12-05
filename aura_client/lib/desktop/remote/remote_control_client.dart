/// Remote Control: which phones are linked to this IDE, and linking a new one.
///
/// Contract: `docs/superpowers/specs/2026-12-05-ide-remote-shared-contract.md`. The phone shows a
/// key (`A7K-92X`, 10 minutes); this side spends it with `POST /api/v3/remote/pair/accept`. A link
/// grants nothing alone -- the phone still needs the daemon's remote-control switch and approves
/// each command itself.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/network/aura_api_client.dart';

/// A phone linked to this account's IDE.
class LinkedPhone {
  const LinkedPhone({required this.linkId, this.phoneName, this.linkedAt, this.lastSeenAt});

  factory LinkedPhone.fromJson(Map<String, dynamic> json) {
    final id = json['link_id'];
    if (id is! String) throw const FormatException('link_id must be a string');
    return LinkedPhone(
      linkId: id,
      phoneName: json['phone_name'] is String ? json['phone_name'] as String : null,
      linkedAt: DateTime.tryParse('${json['linked_at'] ?? ''}'),
      lastSeenAt: DateTime.tryParse('${json['last_seen_at'] ?? ''}'),
    );
  }

  final String linkId;
  final String? phoneName;
  final DateTime? linkedAt;
  final DateTime? lastSeenAt;
}

/// What a typed key is worth before it is sent: six characters from the key alphabet.
/// Accepts any case and any separator, like the server (`normalize_key`).
const String _alphabet = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';

String normalizePairingKey(String raw) =>
    raw.toUpperCase().split('').where(_alphabet.contains).join();

bool isCompletePairingKey(String raw) => normalizePairingKey(raw).length == 6;

/// `a7k92x` -> `A7K-92X`, for the field as the person types.
String formatPairingKey(String raw) {
  final key = normalizePairingKey(raw);
  final capped = key.length > 6 ? key.substring(0, 6) : key;
  return capped.length <= 3 ? capped : '${capped.substring(0, 3)}-${capped.substring(3)}';
}

class RemoteControlClient {
  RemoteControlClient(this._api);

  final AuraApiClient _api;

  /// Links the phone that shows [key]. Returns the link; throws `AuraApiError` (400 for a wrong,
  /// expired or used key, 429 after too many wrong ones).
  Future<LinkedPhone> accept({required String key, required String deviceName, required String platform}) async {
    final body = await _api.json(
      method: 'POST',
      path: '/api/v3/remote/pair/accept',
      body: {'key': normalizePairingKey(key), 'device_name': deviceName, 'platform': platform},
    );
    return LinkedPhone.fromJson({'link_id': body['link_id'], 'phone_name': body['phone_name']});
  }

  Future<List<LinkedPhone>> phones() async {
    final body = await _api.json(method: 'GET', path: '/api/v3/remote/phones');
    final raw = body['phones'];
    if (raw is! List) throw const FormatException('phones must be a list');
    return [for (final p in raw) if (p is Map<String, dynamic>) LinkedPhone.fromJson(p)];
  }

  Future<void> unlink(String linkId) async {
    await _api.json(method: 'DELETE', path: '/api/v3/remote/phones/${Uri.encodeComponent(linkId)}');
  }
}

final remoteControlClientProvider =
    Provider<RemoteControlClient>((ref) => RemoteControlClient(ref.read(auraApiClientProvider)));

final linkedPhonesProvider = FutureProvider.autoDispose<List<LinkedPhone>>(
  (ref) => ref.read(remoteControlClientProvider).phones(),
  retry: (_, _) => null,
);
