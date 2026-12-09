// A sync still running when its provider goes away (the app closing, or a sign-out rebuilding
// the engine) used to set its state afterwards and throw, from a future nobody awaits.
import 'dart:async';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/core/sync/sync_result.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/sync/sync_engine.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

late AppDatabase _db;

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'ann', email: 'ann@example.com', displayName: 'Ann');
}

/// A sync that finishes when the test says so.
class _Gated extends SyncClient {
  _Gated(Ref ref) : super(_db, ref);

  final finish = Completer<SyncResult>();

  @override
  Future<SyncResult> synchronize() => finish.future;
}

const _tick = Duration(milliseconds: 10);

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    _db = AppDatabase.forTesting(NativeDatabase.memory());
  });
  tearDown(() => _db.close());

  for (final outcome in ['succeeds', 'fails']) {
    testWidgets('a sync that $outcome after its engine is disposed changes nothing and throws nothing',
        (tester) async {
      late _Gated sync;
      final container = ProviderContainer(overrides: [
        authProvider.overrideWith(_SignedIn.new),
        databaseProvider.overrideWithValue(_db),
        syncClientProvider.overrideWith((ref) => sync = _Gated(ref)),
      ]);
      container.listen(syncEngineProvider, (_, _) {});
      await tester.pump(_tick);
      await tester.pump(_tick);
      expect(container.read(syncEngineProvider), SyncState.syncing, reason: 'a sync is under way');

      container.dispose();
      if (outcome == 'succeeds') {
        sync.finish.complete(const SyncResult.success());
      } else {
        sync.finish.completeError(StateError('the network went away'));
      }
      await tester.pump(_tick);
      await tester.pump(_tick);
      // An error thrown by the engine would reach here as the test's own failure.
    });
  }
}
