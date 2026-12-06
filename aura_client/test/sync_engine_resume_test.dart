// W-24: a refocused tab or a reconnect syncs promptly, but not on every flicker.
import 'package:aura_client/features/sync/sync_engine.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _CountingEngine extends SyncEngine {
  int syncs = 0;

  @override
  SyncState build() => SyncState.offline;

  @override
  Future<void> synchronize() async => syncs++;
}

void main() {
  test('resume signals sync once per debounce window', () {
    final provider = NotifierProvider<SyncEngine, SyncState>(_CountingEngine.new);
    final container = ProviderContainer();
    addTearDown(container.dispose);
    final engine = container.read(provider.notifier) as _CountingEngine;
    var clock = DateTime.utc(2026, 12, 1, 12);
    engine.now = () => clock;

    engine.onTabResumed();
    expect(engine.syncs, 1, reason: 'the first refocus syncs at once');

    clock = clock.add(const Duration(seconds: 2));
    engine.onTabResumed();
    expect(engine.syncs, 1, reason: 'a second signal inside the window is dropped');

    clock = clock.add(SyncEngine.resumeDebounce);
    engine.onTabResumed();
    expect(engine.syncs, 2, reason: 'after the window it syncs again');
  });
}
