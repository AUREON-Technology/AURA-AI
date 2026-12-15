// The person's paired desktops and whether each is online (`GET /api/v3/remote/desktops`), pairing a
// new one with a key shown on the phone (`POST /remote/pair/keys`), and unlinking
// (`DELETE /remote/desktops/{link_id}`). The contract is the IDE backend's
// (`2026-12-05-ide-backend-api-contract.md`, section 2).
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

@immutable
class PairedComputer {
  const PairedComputer({
    required this.linkId,
    required this.name,
    required this.online,
    this.lastSeen,
    this.remoteControl,
    this.idle = false,
  });

  final String linkId;

  /// What the desktop called itself when it linked; null when it sent no name.
  final String? name;

  /// The server's live answer for this desktop, not a guess from the last time this app looked.
  final bool online;
  final DateTime? lastSeen;

  /// What the desktop's daemon reports, or null when it is not connected.
  final bool? remoteControl;

  /// The link was left idle past its limit; it must be reconnected before it takes commands.
  final bool idle;

  static PairedComputer? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['link_id'];
    if (id is! String || id.isEmpty) return null;
    final name = raw['device_name'];
    final seen = raw['last_active_at'];
    return PairedComputer(
      linkId: id,
      name: name is String && name.trim().isNotEmpty ? name.trim() : null,
      online: raw['online'] == true,
      lastSeen: seen is String ? DateTime.tryParse(seen)?.toLocal() : null,
      remoteControl: raw['remote_control'] is bool ? raw['remote_control'] as bool : null,
      idle: raw['status'] == 'idle_disconnected',
    );
  }
}

/// [supported] is false on a server without the route (older, or not yet deployed): the page says so
/// instead of reading as "no computers".
@immutable
class PairedComputers {
  const PairedComputers({required this.computers, this.supported = true});

  final List<PairedComputer> computers;
  final bool supported;
}

/// A key to type at the computer: valid once, for [expiresIn] (10 minutes today).
@immutable
class PairingKey {
  const PairingKey({required this.pairingId, required this.key, required this.expiresIn});

  final String pairingId;
  final String key;
  final Duration expiresIn;
}

enum PairingState { pending, linked, expired }

@immutable
class PairingProgress {
  const PairingProgress(this.state, {this.desktopName});

  final PairingState state;
  final String? desktopName;
}

class HostDevicesRepository {
  HostDevicesRepository(this._api);

  final AuraApiClient _api;

  Future<PairedComputers> list() async {
    try {
      final json = await _api.json(method: 'GET', path: '/api/v3/remote/desktops');
      final rows = json['desktops'];
      return PairedComputers(computers: [
        if (rows is List)
          for (final row in rows) ?PairedComputer.tryParse(row),
      ]);
    } on AuraApiError catch (e) {
      // A gateway without the route.
      if (e.statusCode == 404) return const PairedComputers(computers: [], supported: false);
      rethrow;
    }
  }

  /// Unlinks the desktop; it has to be paired again before the Engineer can use it.
  Future<void> disconnect(String linkId) =>
      _api.json(method: 'DELETE', path: '/api/v3/remote/desktops/${Uri.encodeComponent(linkId)}');

  /// Re-opens a link left idle past its limit (`POST /remote/desktops/{id}/reconnect`).
  Future<void> reconnect(String linkId) =>
      _api.json(method: 'POST', path: '/api/v3/remote/desktops/${Uri.encodeComponent(linkId)}/reconnect', body: const {});

  Future<PairingKey> createKey() async {
    final json = await _api.json(method: 'POST', path: '/api/v3/remote/pair/keys', body: const {});
    final seconds = json['expires_in'];
    return PairingKey(
      pairingId: json['pairing_id']?.toString() ?? '',
      key: json['key']?.toString() ?? '',
      expiresIn: Duration(seconds: seconds is int && seconds > 0 ? seconds : 600),
    );
  }

  Future<PairingProgress> pairingProgress(String pairingId) async {
    final json = await _api.json(method: 'GET', path: '/api/v3/remote/pair/keys/${Uri.encodeComponent(pairingId)}');
    final desktop = json['desktop'];
    return PairingProgress(
      switch (json['status']) {
        'linked' => PairingState.linked,
        'expired' => PairingState.expired,
        _ => PairingState.pending,
      },
      desktopName: desktop is Map ? desktop['device_name']?.toString() : null,
    );
  }
}

final hostDevicesRepositoryProvider = Provider<HostDevicesRepository>(
  (ref) => HostDevicesRepository(ref.read(auraApiClientProvider)),
);

final pairedComputersProvider = FutureProvider.autoDispose<PairedComputers>(
  (ref) => ref.read(hostDevicesRepositoryProvider).list(),
  retry: (_, _) => null,
);
