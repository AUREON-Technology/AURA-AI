/// Remote Control: which phones are linked to this IDE, and linking a new one.
///
/// Contract: `docs/superpowers/specs/2026-12-05-ide-remote-shared-contract.md`. The phone shows a
/// key (`XXXX-XXXX-XXXX`, 12 characters, 10 minutes); this side spends it with `POST /api/v3/remote/pair/accept`. A link
/// grants nothing alone -- the phone still needs the daemon's remote-control switch and approves
/// each command itself.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/network/aura_api_client.dart';

/// A phone linked to this account's IDE.
class LinkedPhone {
  const LinkedPhone({
    required this.linkId,
    this.phoneName,
    this.linkedAt,
    this.lastSeenAt,
    this.status = 'active',
    this.idleTimeoutMinutes,
  });

  factory LinkedPhone.fromJson(Map<String, dynamic> json) {
    final id = json['link_id'];
    if (id is! String) throw const FormatException('link_id must be a string');
    return LinkedPhone(
      linkId: id,
      phoneName: json['phone_name'] is String
          ? json['phone_name'] as String
          : null,
      linkedAt: DateTime.tryParse('${json['linked_at'] ?? ''}'),
      lastSeenAt: DateTime.tryParse('${json['last_seen_at'] ?? ''}'),
      status: json['status'] is String ? json['status'] as String : 'active',
      idleTimeoutMinutes: json['idle_timeout_minutes'] is int
          ? json['idle_timeout_minutes'] as int
          : null,
    );
  }

  final String linkId;
  final String? phoneName;
  final DateTime? linkedAt;
  final DateTime? lastSeenAt;

  /// `active`, or `idle_disconnected` when the phone has not touched the link for the idle timeout.
  /// An idle link is revived by the phone, never by re-pairing.
  final String status;

  /// Minutes of phone inactivity before the link goes idle; `null` means never.
  final int? idleTimeoutMinutes;

  bool get isIdle => status == 'idle_disconnected';
}

/// A command the phone sent to an IDE session (`message` or `stop`). Unknown kinds are dropped
/// by the reader: the contract is additive.
class RemoteCommand {
  const RemoteCommand({
    required this.seq,
    required this.kind,
    this.text,
    this.linkId,
  });

  final int seq;
  final String kind;
  final String? text;

  /// The link the command came over, set by the IDE when it reads it (not part of the server's
  /// row). A relayed message names it, so the server runs the turn under the phone's rules.
  final String? linkId;

  RemoteCommand withLink(String link) =>
      RemoteCommand(seq: seq, kind: kind, text: text, linkId: link);
}

/// What a typed key is worth before it is sent: twelve characters from the key alphabet, shown
/// `XXXX-XXXX-XXXX` (decision D2, 2026-12-06). Accepts any case and any separator, like the
/// server (`normalize_key`).
const int pairingKeyLength = 12;
const int _pairingKeyGroup = 4;
const String _alphabet = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';

String normalizePairingKey(String raw) =>
    raw.toUpperCase().split('').where(_alphabet.contains).join();

bool isCompletePairingKey(String raw) =>
    normalizePairingKey(raw).length == pairingKeyLength;

/// `a7k92xmnpqr3` -> `A7K9-2XMN-PQR3`, for the field as the person types.
String formatPairingKey(String raw) {
  final key = normalizePairingKey(raw);
  final capped = key.length > pairingKeyLength
      ? key.substring(0, pairingKeyLength)
      : key;
  return [
    for (var i = 0; i < capped.length; i += _pairingKeyGroup)
      capped.substring(
        i,
        i + _pairingKeyGroup > capped.length ? capped.length : i + _pairingKeyGroup,
      ),
  ].join('-');
}

class RemoteControlClient {
  RemoteControlClient(this._api);

  final AuraApiClient _api;

  /// Links the phone that shows [key]. Returns the link; throws `AuraApiError` (400 for a wrong,
  /// expired or used key, 429 after too many wrong ones).
  Future<LinkedPhone> accept({
    required String key,
    required String deviceName,
    required String platform,
  }) async {
    final body = await _api.json(
      method: 'POST',
      path: '/api/v3/remote/pair/accept',
      body: {
        'key': normalizePairingKey(key),
        'device_name': deviceName,
        'platform': platform,
      },
    );
    return LinkedPhone.fromJson({
      'link_id': body['link_id'],
      'phone_name': body['phone_name'],
    });
  }

  Future<List<LinkedPhone>> phones() async {
    final body = await _api.json(method: 'GET', path: '/api/v3/remote/phones');
    final raw = body['phones'];
    if (raw is! List) throw const FormatException('phones must be a list');
    return [
      for (final p in raw)
        if (p is Map<String, dynamic>) LinkedPhone.fromJson(p),
    ];
  }

  /// Marks this IDE alive for [linkId]. Returns the link's status (`active` / `idle_disconnected`).
  /// A heartbeat does not revive an idle link; only the phone can.
  Future<String> heartbeat(String linkId) async {
    final body = await _api.json(
      method: 'POST',
      path: '/api/v3/remote/links/${Uri.encodeComponent(linkId)}/heartbeat',
      body: {'side': 'desktop'},
    );
    return body['status'] is String ? body['status'] as String : 'active';
  }

  /// Sets how long the phone may stay silent before the link goes idle (1..1440 minutes; `null` never).
  Future<void> setIdleTimeout(String linkId, int? minutes) async {
    await _api.json(
      method: 'PATCH',
      path: '/api/v3/remote/links/${Uri.encodeComponent(linkId)}',
      body: {'idle_timeout_minutes': minutes},
    );
  }

  Future<void> putProject(
    String linkId,
    String projectId, {
    required String name,
    int? fileCount,
    String? branch,
  }) async {
    await _api.json(
      method: 'PUT',
      path:
          '/api/v3/remote/links/${Uri.encodeComponent(linkId)}/projects/${Uri.encodeComponent(projectId)}',
      body: {'name': name, 'file_count': fileCount, 'branch': branch},
    );
  }

  Future<void> putSession(
    String linkId,
    String sessionId, {
    required String projectId,
    required String title,
    required String status,
  }) async {
    await _api.json(
      method: 'PUT',
      path:
          '/api/v3/remote/links/${Uri.encodeComponent(linkId)}/sessions/${Uri.encodeComponent(sessionId)}',
      body: {'project_id': projectId, 'title': title, 'status': status},
    );
  }

  /// Appends [events] (max 50) to the session; returns the server's last sequence number.
  Future<int> postEvents(
    String linkId,
    String sessionId,
    List<Map<String, dynamic>> events,
  ) async {
    final body = await _api.json(
      method: 'POST',
      path:
          '/api/v3/remote/links/${Uri.encodeComponent(linkId)}/sessions/${Uri.encodeComponent(sessionId)}/events',
      body: {'events': events},
    );
    return body['last_seq'] is int ? body['last_seq'] as int : 0;
  }

  /// Commands the phone sent after [after]. Does not wait (the caller polls).
  Future<List<RemoteCommand>> commands(
    String linkId,
    String sessionId, {
    required int after,
  }) async {
    final body = await _api.json(
      method: 'GET',
      path:
          '/api/v3/remote/links/${Uri.encodeComponent(linkId)}/sessions/${Uri.encodeComponent(sessionId)}'
          '/commands?after=$after',
    );
    final raw = body['commands'];
    if (raw is! List) return const [];
    return [
      for (final c in raw)
        if (c is Map && c['seq'] is int && c['kind'] is String)
          RemoteCommand(
            seq: c['seq'] as int,
            kind: c['kind'] as String,
            text: c['text'] is String ? c['text'] as String : null,
          ),
    ];
  }

  Future<void> unlink(String linkId) async {
    await _api.json(
      method: 'DELETE',
      path: '/api/v3/remote/phones/${Uri.encodeComponent(linkId)}',
    );
  }
}

final remoteControlClientProvider = Provider<RemoteControlClient>(
  (ref) => RemoteControlClient(ref.read(auraApiClientProvider)),
);

final linkedPhonesProvider = FutureProvider.autoDispose<List<LinkedPhone>>(
  (ref) => ref.read(remoteControlClientProvider).phones(),
  retry: (_, _) => null,
);
