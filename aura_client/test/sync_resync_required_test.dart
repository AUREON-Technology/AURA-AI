// KAN-230: when the server says `resync_required` (it purged old tombstones while this device was
// offline), the device drops its synced rows, keeps what is still waiting to be pushed, forgets its
// cursor, and pulls everything again -- once.
import 'dart:convert';

import 'package:aura_client/core/auth/refresh_token_store.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemoryStore implements RefreshTokenStore {
  String? token;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String value) async => token = value;

  @override
  Future<void> delete() async => token = null;
}

class _SignedInTokens extends TokenManager {
  _SignedInTokens(super.ref) : super(store: _MemoryStore());

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

const _kept = '11111111-1111-1111-1111-111111111111';
const _gone = '22222222-2222-2222-2222-222222222222';
const _fresh = '33333333-3333-3333-3333-333333333333';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
  });

  tearDown(() => db.close());

  Map<String, dynamic> financeRow(String id) => {
        'id': id,
        'type': 'expense',
        'amount': 12.5,
        'category': 'food',
        'description_enc': null,
        'occurred_at': '2026-11-18T10:00:00Z',
        'created_at': '2026-11-18T10:00:00Z',
        'updated_at': '2026-11-18T10:00:00Z',
        'deleted_at': null,
      };

  test('resync_required clears synced rows but keeps unsynced work, then pulls from scratch', () async {
    // Two rows the server will no longer mention (one deleted elsewhere), one with a push still waiting.
    for (final id in [_kept, _gone]) {
      await db.into(db.financeRecords).insert(FinanceRecordsCompanion.insert(
            id: id,
            type: 'expense',
            amount: 1,
            category: 'food',
            date: DateTime.utc(2026, 1, 1),
            createdAt: DateTime.utc(2026, 1, 1),
          ));
    }
    await db.into(db.outboxEntries).insert(OutboxEntriesCompanion.insert(
          id: 'o1',
          targetTable: 'finance_records',
          recordId: _kept,
          operation: 'upsert',
          payloadJson: const Value('{}'),
          clientUpdatedAt: DateTime.utc(2026, 1, 2),
          createdAt: DateTime.utc(2026, 1, 2),
        ));
    await db.setSyncCursor('txid:10');

    final queries = <Map<String, String>>[];
    final server = MockClient((request) async {
      queries.add(request.url.queryParameters);
      if (request.url.queryParameters.containsKey('since')) {
        return http.Response(
            jsonEncode({'data': {}, 'cursor': '', 'has_more': false, 'resync_required': true}), 200);
      }
      return http.Response(
          jsonEncode({
            'cursor': 'txid:99',
            'data': {
              'finance_records': [financeRow(_fresh)],
            },
          }),
          200);
    });
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _SignedInTokens(ref)),
      syncClientProvider.overrideWith((ref) => SyncClient(db, ref, httpClient: server)),
    ]);
    addTearDown(container.dispose);

    final result = await container.read(syncClientProvider).pull();

    expect(result.ok, isTrue);
    expect(queries.length, 2, reason: 'the stale pull, then one full pull');
    expect(queries.first['since'], 'txid:10');
    expect(queries.last.containsKey('since'), isFalse, reason: 'the second pull starts from scratch');
    final ids = (await db.select(db.financeRecords).get()).map((t) => t.id).toSet();
    expect(ids, {_kept, _fresh}, reason: 'the row deleted elsewhere is gone, the unsynced one stays');
    expect(await db.getSyncCursor(), 'txid:99');
  });

  test('a server that keeps asking for a resync does not loop', () async {
    var calls = 0;
    final server = MockClient((request) async {
      calls++;
      return http.Response(jsonEncode({'data': {}, 'cursor': '', 'resync_required': true}), 200);
    });
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _SignedInTokens(ref)),
      syncClientProvider.overrideWith((ref) => SyncClient(db, ref, httpClient: server)),
    ]);
    addTearDown(container.dispose);

    final result = await container.read(syncClientProvider).pull();

    expect(result.ok, isFalse);
    expect(calls, 2);
  });
}
