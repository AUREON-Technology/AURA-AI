// Schema 17 drops `agent_configurations` (agent audit F13): per-persona custom system instructions
// that nothing read or sent. A device upgrading from 16 must lose that table and nothing else.
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

Future<bool> _hasTable(AppDatabase db, String name) async {
  final rows = await db
      .customSelect("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
          variables: [Variable.withString(name)])
      .get();
  return rows.isNotEmpty;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory dir;
  late File file;

  setUp(() async {
    await EncryptionService.init();
    dir = await Directory.systemTemp.createTemp('aura_migration_');
    file = File('${dir.path}/app.sqlite');
  });

  tearDown(() async {
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  test('the schema is at version 17 and a fresh database has no agent_configurations', () async {
    final db = AppDatabase.forTesting(NativeDatabase(file));
    addTearDown(db.close);
    expect(db.schemaVersion, 17);
    expect(await _hasTable(db, 'agent_configurations'), isFalse);
    expect(await _hasTable(db, 'tasks'), isTrue);
  });

  test('upgrading from 16 drops the table and keeps every other row', () async {
    // A version-16 database: the full current schema, plus the table that existed then.
    final before = AppDatabase.forTesting(NativeDatabase(file));
    await before
        .into(before.syncMetadata)
        .insert(SyncMetadataCompanion.insert(key: 'keep', value: 'me'));
    await before.customStatement(
        'CREATE TABLE agent_configurations (agent_id TEXT NOT NULL PRIMARY KEY, '
        'system_instruction TEXT NOT NULL, updated_at INTEGER NOT NULL)');
    await before.customStatement(
        "INSERT INTO agent_configurations VALUES ('orchestrator', 'be brief', 0)");
    await before.customStatement('PRAGMA user_version = 16');
    expect(await _hasTable(before, 'agent_configurations'), isTrue);
    await before.close();

    final after = AppDatabase.forTesting(NativeDatabase(file));
    addTearDown(after.close);
    expect(await _hasTable(after, 'agent_configurations'), isFalse);
    final version = await after.customSelect('PRAGMA user_version').getSingle();
    expect(version.read<int>('user_version'), 17);
    final kept = await after.select(after.syncMetadata).get();
    expect(kept.map((r) => '${r.key}=${r.value}'), ['keep=me'],
        reason: 'the migration must touch nothing else');
  });
}
