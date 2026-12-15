// `GET /api/v3/host/status`: whether the paired desktop daemon is connected *and answering*.
//
// `GET /host/folders` ([HostFoldersClient]) tells the Engineer chat which folders to offer. This
// route is the read-only status the backend keeps for the computer itself: `reachable` is false
// when the daemon holds a connection but did not answer a status call (an older daemon, or one that
// went away mid-call), which `/host/folders` cannot say. It is read-only by design: the daemon is
// the person's own process and is never started or stopped from the server (ADR-011).
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';

/// What `GET /host/status` says about the person's computer.
class HostStatus {
  const HostStatus({required this.connected, this.reachable = true, this.deviceId, this.protocol, this.remoteControl});

  factory HostStatus.fromJson(Map<String, dynamic> json) {
    final connected = json['connected'] == true;
    final daemons = json['daemons'];
    final first = daemons is List && daemons.isNotEmpty && daemons.first is Map ? daemons.first as Map : null;
    String? text(Object? v) {
      final s = v?.toString();
      return s == null || s.isEmpty ? null : s;
    }

    return HostStatus(
      connected: connected,
      reachable: first == null ? true : first['reachable'] != false,
      deviceId: first == null ? null : text(first['device_id']),
      protocol: first == null ? null : (first['protocol'] is num ? (first['protocol'] as num).toInt() : null),
      remoteControl: first != null && first['remote_control'] is bool ? first['remote_control'] as bool : null,
    );
  }

  /// A daemon holds a connection to the server.
  final bool connected;

  /// It answered the server's status call. False for a connected daemon that did not.
  final bool reachable;

  /// Which paired computer this is (the most recently connected one).
  final String? deviceId;

  /// The protocol version the daemon declared; null for a daemon too old to declare one.
  final int? protocol;

  /// The daemon's "allow control from other devices" flag; null when it did not answer.
  final bool? remoteControl;

  /// Connected but silent: shown as a warning, never as "offline".
  bool get connectedButSilent => connected && !reachable;
}

class HostStatusClient {
  HostStatusClient(this._ref);

  final Ref _ref;

  static const path = '/api/v3/host/status';

  Future<HostStatus> fetch() async =>
      HostStatus.fromJson(await _ref.read(auraApiClientProvider).json(method: 'GET', path: path));
}

final hostStatusClientProvider = Provider<HostStatusClient>((ref) => HostStatusClient(ref));

/// Not retried: a failure is simply "unknown", and the page that shows it stays usable.
final hostStatusProvider = FutureProvider.autoDispose<HostStatus>(
  (ref) => ref.read(hostStatusClientProvider).fetch(),
  retry: (_, _) => null,
);
