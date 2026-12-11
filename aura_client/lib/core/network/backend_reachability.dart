/// Whether this device can reach the AURA server, as the app's own traffic shows it (UX-16).
///
/// There is no OS connectivity plugin here on purpose: an OS "online" flag says nothing about
/// whether *AURA* answers (a captive portal, a down gateway and a blocked host all look online),
/// and adding one would be a new dependency. So the signal is what the app already learns:
///
/// * every answer the shared API client gets, of any status, proves the server reachable;
/// * a request that fails as unreachable (refused, DNS, no answer before its deadline) marks it
///   unreachable;
/// * the sync engine, which already runs about once a minute while signed in, reports the same.
///
/// It starts [BackendReachability.unknown], which shows nothing: the app never claims to be
/// connected, or offline, before any traffic has said so. No timer runs here; the banner's
/// "Try again" asks the health route once, and the next request that gets an answer clears it.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'aura_api_client.dart';

enum BackendReachability { unknown, reachable, unreachable }

class BackendReachabilityState {
  const BackendReachabilityState({
    this.status = BackendReachability.unknown,
    this.since,
    this.checking = false,
  });

  final BackendReachability status;

  /// When the current status began; null while unknown.
  final DateTime? since;

  /// A check the user asked for is in flight.
  final bool checking;

  bool get isUnreachable => status == BackendReachability.unreachable;
}

class BackendReachabilityNotifier extends Notifier<BackendReachabilityState> {
  /// Overridable clock for tests.
  DateTime Function() now = DateTime.now;

  @override
  BackendReachabilityState build() => const BackendReachabilityState();

  /// The server answered something. A status code says nothing about the network path, so a
  /// 4xx or 5xx counts too: that screen shows its own error.
  void reportReachable() {
    if (state.status == BackendReachability.reachable && !state.checking) return;
    state = BackendReachabilityState(status: BackendReachability.reachable, since: now());
  }

  /// A request could not reach the server at all.
  void reportUnreachable() {
    if (state.status == BackendReachability.unreachable && !state.checking) return;
    state = BackendReachabilityState(
      status: BackendReachability.unreachable,
      // Keep the first time it went away, so "since" does not reset on every failed request.
      since: state.status == BackendReachability.unreachable ? state.since : now(),
    );
  }

  /// Asks the server's health route once. Any answer means reachable.
  Future<void> checkNow() async {
    if (state.checking) return;
    state = BackendReachabilityState(status: state.status, since: state.since, checking: true);
    try {
      await ref.read(auraApiClientProvider).probeHealth();
      if (ref.mounted) reportReachable();
    } catch (_) {
      if (ref.mounted) reportUnreachable();
    }
  }
}

final backendReachabilityProvider =
    NotifierProvider<BackendReachabilityNotifier, BackendReachabilityState>(
  BackendReachabilityNotifier.new,
);
