// The person's paired computers and whether each is online (`GET /api/v3/host/devices`), and the
// one way to unpair a computer (`/auth/desktop/devices/revoke`, which already exists).
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/auth/desktop_devices_client.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

@immutable
class PairedComputer {
  const PairedComputer({
    required this.deviceId,
    required this.name,
    required this.online,
    this.lastSeen,
    this.remoteControl,
  });

  final String deviceId;

  /// What the computer called itself when it was paired; null for one paired before names existed.
  final String? name;

  /// The server's live answer, not a guess from the last time this app looked.
  final bool online;
  final DateTime? lastSeen;

  /// What the computer itself said, or null: offline, too old to say, or slow to answer.
  final bool? remoteControl;

  static PairedComputer? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['device_id'];
    if (id is! String || id.isEmpty) return null;
    final name = raw['name'];
    final seen = raw['last_seen'];
    return PairedComputer(
      deviceId: id,
      name: name is String && name.trim().isNotEmpty ? name.trim() : null,
      online: raw['online'] == true,
      lastSeen: seen is String ? DateTime.tryParse(seen)?.toLocal() : null,
      remoteControl: raw['remote_control'] is bool ? raw['remote_control'] as bool : null,
    );
  }
}

/// [supported] is false on a server without the route (older, or no device registry): the page says
/// so instead of reading as "no computers".
@immutable
class PairedComputers {
  const PairedComputers({required this.computers, this.supported = true});

  final List<PairedComputer> computers;
  final bool supported;
}

class HostDevicesRepository {
  HostDevicesRepository(this._api, this._revoker);

  final AuraApiClient _api;
  final Future<void> Function(String deviceId) _revoker;

  Future<PairedComputers> list() async {
    try {
      final json = await _api.json(method: 'GET', path: '/api/v3/host/devices');
      final rows = json['devices'];
      return PairedComputers(
        supported: json['supported'] != false,
        computers: [
          if (rows is List)
            for (final row in rows) ?PairedComputer.tryParse(row),
        ],
      );
    } on AuraApiError catch (e) {
      // An older gateway has no such route.
      if (e.statusCode == 404) return const PairedComputers(computers: [], supported: false);
      rethrow;
    }
  }

  /// Unpairs the computer; it must be paired again before the Engineer can use it.
  Future<void> disconnect(String deviceId) => _revoker(deviceId);
}

final hostDevicesRepositoryProvider = Provider<HostDevicesRepository>(
  (ref) => HostDevicesRepository(
    ref.read(auraApiClientProvider),
    (id) => ref.read(desktopDevicesClientProvider).revoke(id),
  ),
);

final pairedComputersProvider = FutureProvider.autoDispose<PairedComputers>(
  (ref) => ref.read(hostDevicesRepositoryProvider).list(),
);
