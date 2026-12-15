// The server's notification inbox (`/api/v3/notifications`, backend api/notifications.py).
//
// A server notification is a kind and its parameters, never prose: this client turns the kind into
// a localized title and message. Every call goes through [AuraApiClient] (JWT, attestation,
// correlation id), and a non-2xx answer throws [AuraApiError].

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/aura_api_client.dart';
import '../../core/network/aura_api_error.dart';
import '../auth/presentation/auth_provider.dart';

/// One notification as the server sends it.
class ServerNotification {
  const ServerNotification({
    required this.id,
    required this.kind,
    required this.params,
    required this.read,
    required this.createdAt,
  });

  final String id;
  final String kind;
  final Map<String, dynamic> params;
  final bool read;
  final DateTime createdAt;

  /// Null when the row is not a usable notification (no id, or an unreadable date), so one bad
  /// row cannot hide the rest of the inbox.
  static ServerNotification? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id'];
    final kind = raw['kind'];
    final created = DateTime.tryParse('${raw['created_at']}');
    if (id is! String || kind is! String || created == null) return null;
    final params = raw['params'];
    return ServerNotification(
      id: id,
      kind: kind,
      params: params is Map ? Map<String, dynamic>.from(params) : const {},
      read: raw['read'] == true,
      createdAt: created.toLocal(),
    );
  }
}

/// A page of the inbox and the badge number the server counted.
class ServerInbox {
  const ServerInbox({required this.items, required this.unread, this.unreachable = false});

  static const empty = ServerInbox(items: [], unread: 0);

  /// The server could not be asked (offline, or it failed): the list is the device's alone, and
  /// the centre says so instead of reading as "no notifications" (audit C6).
  static const unavailable = ServerInbox(items: [], unread: 0, unreachable: true);

  final List<ServerNotification> items;
  final int unread;
  final bool unreachable;
}

class NotificationsClient {
  NotificationsClient(this._ref);

  final Ref _ref;

  AuraApiClient get _api => _ref.read(auraApiClientProvider);

  /// Newest first. [limit] is the server's page size (1-100).
  Future<ServerInbox> list({int limit = 50}) async {
    final json = await _api.json(method: 'GET', path: '/api/v3/notifications?limit=$limit');
    final rows = json['notifications'];
    final unread = json['unread_count'];
    return ServerInbox(
      items: [
        if (rows is List)
          for (final row in rows)
            ?ServerNotification.tryParse(row),
      ],
      unread: unread is int ? unread : 0,
    );
  }

  /// Marks every unread notification read; returns how many were.
  Future<int> markAllRead() async {
    final json = await _api.json(method: 'POST', path: '/api/v3/notifications/read-all');
    final marked = json['marked'];
    return marked is int ? marked : 0;
  }

  /// `POST /notifications/{id}/read`: marks one notification read, so tapping it clears just that
  /// one from the server's unread count. Throws [AuraApiError] (404 for one that is gone).
  Future<void> markRead(String id) =>
      _api.json(method: 'POST', path: '/api/v3/notifications/${Uri.encodeComponent(id)}/read');

  Future<void> delete(String id) =>
      _api.json(method: 'DELETE', path: '/api/v3/notifications/${Uri.encodeComponent(id)}');
}

final notificationsClientProvider = Provider<NotificationsClient>((ref) => NotificationsClient(ref));

/// The signed-in person's server inbox. Empty while signed out, and when the server cannot be
/// reached or has no inbox (a deployment without notification storage answers 404): the centre
/// still shows what the device itself knows, and the bell must never turn into an error.
final serverInboxProvider = FutureProvider.autoDispose<ServerInbox>((ref) async {
  if (ref.watch(authProvider).value == null) return ServerInbox.empty;
  // The server has no push (api/notifications.py): a client learns of a new notification by asking,
  // so the bell asks again each minute while it is on screen.
  final refresh = Timer(const Duration(minutes: 1), ref.invalidateSelf);
  ref.onDispose(refresh.cancel);
  try {
    return await ref.read(notificationsClientProvider).list();
  } on AuraApiError catch (e) {
    // 404: a deployment without an inbox, which is not a failure. Anything else is.
    return e.statusCode == 404 ? ServerInbox.empty : ServerInbox.unavailable;
  }
});
