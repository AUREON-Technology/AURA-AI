import 'dart:async';
import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/network/backend_reachability.dart';
import '../../core/platform/page_lifecycle.dart';
import '../../core/sync/sync_client.dart';
import '../../core/sync/sync_result.dart';
import '../../features/auth/presentation/auth_provider.dart';
import '../chat/data/chat_repository.dart';

enum SyncState {
  synced,
  syncing,
  offline,
  error,
}

/// V2: thin state wrapper around [SyncClient] (Doc/V2_BLUEPRINT.md §5/§7).
/// V1's `SyncEngine` was 577 lines of direct Firestore reads/writes with
/// five duplicated per-table LWW comparators; that entire mechanism (and
/// the Firebase Auth session that existed only to satisfy Firestore's
/// security rules) is retired in favor of the backend's Postgres-backed
/// cursor sync — the server does the diffing now, this class just tracks
/// UI state and the periodic trigger. Public shape (`syncEngineProvider`,
/// `SyncState`, `.synchronize()`) is unchanged so `chat_page.dart` didn't
/// need to change.
///
/// The engine follows the session (F1): signed out it is idle, with no timer; signing in rebuilds
/// it, which syncs at once and then every minute; signing out rebuilds it again, cancelling the
/// timer. `signedInSessionProvider` keeps it listened at app scope, so this runs whatever screen
/// is open -- the desktop shell included, which never showed the chat header that used to be the
/// only thing building it.
class SyncEngine extends Notifier<SyncState> {
  Timer? _syncTimer;
  StreamSubscription<void>? _resumeSub;
  DateTime? _lastResumeSync;

  /// Minimum gap between syncs triggered by tab focus / coming online (W-24): switching tabs
  /// quickly, or a flapping connection, must not fire a push+pull each time.
  static const resumeDebounce = Duration(seconds: 5);

  /// Overridable clock so the debounce is testable.
  @visibleForTesting
  DateTime Function() now = DateTime.now;

  /// Syncs because the tab was refocused or the browser came back online, unless one was
  /// triggered that way within [resumeDebounce].
  @visibleForTesting
  void onTabResumed() {
    final at = now();
    final last = _lastResumeSync;
    if (last != null && at.difference(last) < resumeDebounce) return;
    _lastResumeSync = at;
    synchronize();
  }

  @override
  SyncState build() {
    final signedIn = ref.watch(authProvider.select((auth) => auth.value != null));
    if (!signedIn) return SyncState.offline;

    _syncTimer = Timer.periodic(const Duration(seconds: 60), (_) {
      synchronize();
    });
    _resumeSub = tabResumeSignals().listen((_) => onTabResumed());
    ref.onDispose(() {
      _syncTimer?.cancel();
      _resumeSub?.cancel();
    });

    Future.microtask(() {
      if (!ref.mounted) return;
      // Replies a previous session left mid-stream (a closed tab) are marked as interrupted
      // (W-10). Not awaited: the first sync must not wait on it, and a recovered row that missed
      // this push goes with the next one. A failure here must not cost the sync.
      unawaited(ref.read(chatRepositoryProvider).recoverInterruptedTurns().then((_) {}, onError: (_) {}));
      synchronize();
    });
    return SyncState.offline;
  }

  Future<void> synchronize() async {
    if (state == SyncState.syncing) return;

    final authState = ref.read(authProvider);
    if (authState.value == null) {
      state = SyncState.offline;
      return;
    }

    state = SyncState.syncing;
    try {
      final result = await ref.read(syncClientProvider).synchronize();
      // The engine may be gone by now (the app closing, a sign-out rebuilding it): its state is
      // not ours to set any more, and nobody is awaiting this to hear about it.
      if (!ref.mounted) return;
      _reportReachability(result);
      if (result.ok) {
        state = SyncState.synced;
        return;
      }
      switch (result.failure) {
        case SyncFailureKind.unauthorized:
        case SyncFailureKind.unknown:
          state = SyncState.error;
        case SyncFailureKind.unavailable:
        case SyncFailureKind.network:
        case null:
          state = SyncState.offline;
      }
    } catch (_) {
      if (ref.mounted) state = SyncState.error;
    }
  }

  /// The minute-by-minute sync is the one request that runs while the user is idle, so it is
  /// what notices the server going away or coming back (UX-16). A finished sync or a 503 is an
  /// answer from the server. A `network` failure is not proof on its own (the sync client also
  /// files a local error under it), so it asks the health route once and lets that decide.
  void _reportReachability(SyncResult result) {
    final notifier = ref.read(backendReachabilityProvider.notifier);
    if (result.ok || result.failure == SyncFailureKind.unavailable) {
      notifier.reportReachable();
    } else if (result.failure == SyncFailureKind.network) {
      unawaited(notifier.checkNow());
    }
  }
}

final syncEngineProvider = NotifierProvider<SyncEngine, SyncState>(() {
  return SyncEngine();
});
