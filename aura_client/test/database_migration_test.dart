// KAN-86: every Drift schema version upgrades to the current one without a crash or lost data.
//
// There are no stored per-version schema dumps and the repository's history is too shallow to
// regenerate them, so each old version is *derived*: a fresh current-version database is created,
// seeded with rows, and then the later steps are undone using the table below, which lists exactly
// what each `if (from < N)` block of `AppDatabase.migration` added (read from that code). What
// remains is that version's tables and columns holding that version's rows. Reopening it runs the
// real `onUpgrade` from there. `every migration step is in the table` fails when a step is added
// to `onUpgrade` without a line here, so a schema 20 cannot ship untested.
//
// Not covered: the browser storage engine. The web build runs this same `onUpgrade` over
// sqlite3.wasm (`open_connection_web.dart`); the SQL is identical, but IndexedDB/OPFS persistence
// is not exercised on a headless native test host.
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

/// What the `from < version` block of `onUpgrade` introduced. [tables] are created by it,
/// [columns] added to existing tables.
class _Step {
  const _Step(this.version, {this.tables = const [], this.columns = const {}});
  final int version;
  final List<String> tables;
  final Map<String, List<String>> columns;
}

const _steps = <_Step>[
  _Step(2, tables: ['user_memories']),
  _Step(3, tables: ['pending_deletes'], columns: {
    'tasks': ['is_synced', 'updated_at'],
    'calendar_events': ['is_synced', 'updated_at'],
    'finance_records': ['is_synced', 'updated_at'],
    'health_records': ['is_synced', 'updated_at'],
  }),
  _Step(4, tables: ['learning_logs', 'offline_model_weights']),
  _Step(5, tables: ['telemetry_logs']),
  _Step(6, columns: {'user_memories': ['is_synced', 'updated_at']}),
  _Step(7, tables: ['outbox_entries', 'sync_metadata']),
  _Step(8, columns: {'messages': ['citations_json', 'tool_calls_json', 'agent_id']}),
  _Step(9, columns: {'messages': ['updated_at']}),
  _Step(10, columns: {'messages': ['turn_id', 'turn_meta_json']}),
  _Step(11, tables: ['projects', 'goals']),
  _Step(12, tables: [
    'desktop_workspaces',
    'desktop_editor_state',
    'desktop_terminal_state',
    'desktop_layout_state',
    'desktop_agent_state',
  ]),
  _Step(13, columns: {'outbox_entries': ['attempts', 'last_error']}),
  _Step(14, tables: ['desktop_unsaved_buffers']),
  _Step(15), // data only: rekeyHealthDays
  _Step(16), // data only: desktop_terminal_state wiped
  _Step(17, tables: ['conversations']),
  _Step(18), // agent_configurations dropped; recreated below for older versions
  _Step(19, columns: {'tasks': ['remind_at', 'repeat_rule']}),
];

const _current = 19;
const _uuid = '11111111-1111-1111-1111-111111111111';

Future<List<Map<String, Object?>>> _rows(AppDatabase db, String sql) async =>
    (await db.customSelect(sql).get()).map((r) => r.data).toList();

Future<Set<String>> _tables(AppDatabase db) async => (await _rows(db,
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
    .map((r) => r['name']! as String)
    .toSet();

/// `table.column:type:notnull:pk` for every column, to compare a migrated schema with a fresh one.
Future<Map<String, Set<String>>> _shape(AppDatabase db) async {
  final shape = <String, Set<String>>{};
  for (final table in await _tables(db)) {
    final info = await _rows(db, 'PRAGMA table_info("$table")');
    shape[table] = info.map((c) => '${c['name']}:${c['type']}:${c['notnull']}:${c['pk']}').toSet();
  }
  return shape;
}

/// Inserts one row into [table], filling every NOT NULL column that has no default from its type.
Future<void> _seed(AppDatabase db, String table, Map<String, Object?> values) async {
  final info = await _rows(db, 'PRAGMA table_info("$table")');
  final row = <String, Object?>{};
  for (final c in info) {
    final name = c['name']! as String;
    if (values.containsKey(name)) {
      row[name] = values[name];
    } else if (c['notnull'] == 1 && c['dflt_value'] == null) {
      row[name] = (c['type'] as String).toUpperCase().contains('INT') ? 0 : 'x';
    }
  }
  final names = row.keys.map((n) => '"$n"').join(',');
  final marks = List.filled(row.length, '?').join(',');
  await db.customStatement('INSERT INTO "$table" ($names) VALUES ($marks)', row.values.toList());
}

/// Rows written while the schema was still current, so they survive the undoing below in the
/// shape the older version had.
Future<void> _seedAll(AppDatabase db) async {
  final day = DateTime.utc(2026, 11, 1, 10).millisecondsSinceEpoch ~/ 1000;
  await _seed(db, 'tasks', {'id': 't1', 'title': 'Pay rent'});
  await _seed(db, 'calendar_events', {'id': 'c1'});
  await _seed(db, 'finance_records', {'id': 'f1'});
  await _seed(db, 'health_records', {'id': 'h1', 'record_date': day, 'created_at': day});
  // The same local day, written under a different instant: schema 15 merges these.
  await _seed(db, 'health_records', {'id': 'h2', 'record_date': day + 3600, 'created_at': day});
  await _seed(db, 'messages', {'id': 'm1', 'content': 'hello there'});
  await _seed(db, 'user_memories', {'id': 'u1', 'fact': 'I live in Cairo'});
  await _seed(db, 'projects', {'id': 'p1'});
  await _seed(db, 'goals', {'id': 'g1'});
  await _seed(db, 'pending_deletes', {'record_id': 'd1', 'target_table': 'tasks'});
  await _seed(db, 'learning_logs', {'id': 'l1', 'prompt': 'q', 'response': 'a'});
  await _seed(db, 'offline_model_weights', {'id': 'w1'});
  await _seed(db, 'telemetry_logs', {'id': 'e1'});
  await _seed(db, 'sync_metadata', {'key': 'cursor', 'value': 'c-1'});
  // Two sync rows queued for memories: a decimal id (F-13: the server can never accept it, schema
  // 13 removes it) and a UUID (kept).
  await _seed(db, 'outbox_entries', {'id': 'o1', 'target_table': 'memories', 'record_id': '1234567890'});
  await _seed(db, 'outbox_entries', {'id': 'o2', 'target_table': 'memories', 'record_id': _uuid});
  await _seed(db, 'outbox_entries', {'id': 'o3', 'target_table': 'tasks', 'record_id': 't1'});
  await _seed(db, 'desktop_workspaces', {'id': 'w', 'root_path': '/p'});
  await _seed(db, 'desktop_editor_state', {'workspace_id': 'w'});
  await _seed(db, 'desktop_terminal_state', {'workspace_id': 'w', 'sessions_json': 'plain scrollback'});
  await _seed(db, 'desktop_layout_state', {'workspace_id': 'w'});
  await _seed(db, 'desktop_agent_state', {'workspace_id': 'w'});
  await _seed(db, 'desktop_unsaved_buffers', {'workspace_id': 'w', 'tab_id': 'tab'});
  await _seed(db, 'conversations', {'id': 'cv1', 'conversation_id': 'conv'});
}

/// Rewinds a current-version database to [version] by undoing every later step.
Future<void> _rewindTo(AppDatabase db, int version) async {
  for (final step in _steps.reversed) {
    if (step.version <= version) break;
    for (final entry in step.columns.entries) {
      for (final column in entry.value) {
        await db.customStatement('ALTER TABLE "${entry.key}" DROP COLUMN "$column"');
      }
    }
    for (final table in step.tables) {
      await db.customStatement('DROP TABLE "$table"');
    }
  }
  if (version < 18) {
    await db.customStatement(
        'CREATE TABLE agent_configurations (agent_id TEXT NOT NULL PRIMARY KEY, '
        'system_instruction TEXT NOT NULL, updated_at INTEGER NOT NULL)');
    await db.customStatement("INSERT INTO agent_configurations VALUES ('orchestrator', 'be brief', 0)");
  }
  await db.customStatement('PRAGMA user_version = $version');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory dir;
  late File file;
  late Map<String, Set<String>> freshShape;

  setUp(() async {
    await EncryptionService.init();
    dir = await Directory.systemTemp.createTemp('aura_schema_');
    file = File('${dir.path}/app.sqlite');
    final fresh = AppDatabase.forTesting(NativeDatabase.memory());
    freshShape = await _shape(fresh);
    await fresh.close();
  });

  tearDown(() async {
    if (await dir.exists()) await dir.delete(recursive: true);
  });

  /// A database as it stood at [version], written to [file] and closed.
  Future<void> writeVersion(int version) async {
    final db = AppDatabase.forTesting(NativeDatabase(file));
    await _seedAll(db);
    await _rewindTo(db, version);
    await db.close();
  }

  test('the table lists every migration step', () {
    final source = File('lib/core/database/database.dart').readAsStringSync();
    final inCode = RegExp(r'if \(from < (\d+)\)')
        .allMatches(source)
        .map((m) => int.parse(m.group(1)!))
        .toSet();
    expect(_steps.map((s) => s.version).toSet(), inCode,
        reason: 'a new `from < N` block needs a _Step here, or its upgrade goes untested');
    expect(AppDatabase.forTesting(NativeDatabase.memory()).schemaVersion, _current);
  });

  test('a fresh database at the current version is created with every table', () {
    expect(freshShape.keys, containsAll(['tasks', 'messages', 'conversations', 'outbox_entries']));
    expect(freshShape.keys, isNot(contains('agent_configurations')));
  });

  for (var from = 1; from < _current; from++) {
    group('upgrading from schema $from', () {
      late AppDatabase db;

      setUp(() async {
        await writeVersion(from);
        db = AppDatabase.forTesting(NativeDatabase(file));
        addTearDown(db.close);
      });

      test('opens without a crash and ends at the current version', () async {
        final version = await _rows(db, 'PRAGMA user_version');
        expect(version.single['user_version'], _current);
      });

      test('ends with exactly the current schema', () async {
        expect(await _shape(db), freshShape,
            reason: 'tables and columns after upgrading from $from differ from a fresh database');
      });

      test('keeps the user\'s rows', () async {
        Future<List<Object?>> ids(String table, String column) async =>
            (await _rows(db, 'SELECT "$column" AS v FROM "$table" ORDER BY 1')).map((r) => r['v']).toList();

        // Tables that already existed at [from] keep their rows. (user_memories exists from 2,
        // sync_metadata from 7, conversations from 17.)
        expect(await ids('tasks', 'id'), ['t1']);
        expect(await ids('calendar_events', 'id'), ['c1']);
        expect(await ids('finance_records', 'id'), ['f1']);
        expect(await ids('messages', 'id'), ['m1']);
        if (from >= 2) expect(await ids('user_memories', 'id'), ['u1']);
        if (from >= 3) expect(await ids('pending_deletes', 'record_id'), ['d1']);
        if (from >= 4) expect(await ids('learning_logs', 'id'), ['l1']);
        if (from >= 4) expect(await ids('offline_model_weights', 'id'), ['w1']);
        if (from >= 5) expect(await ids('telemetry_logs', 'id'), ['e1']);
        if (from >= 7) expect(await ids('sync_metadata', 'key'), ['cursor']);
        if (from >= 11) expect(await ids('projects', 'id'), ['p1']);
        if (from >= 11) expect(await ids('goals', 'id'), ['g1']);
        if (from >= 12) expect(await ids('desktop_workspaces', 'id'), ['w']);
        if (from >= 12) expect(await ids('desktop_editor_state', 'workspace_id'), ['w']);
        if (from >= 12) expect(await ids('desktop_layout_state', 'workspace_id'), ['w']);
        if (from >= 12) expect(await ids('desktop_agent_state', 'workspace_id'), ['w']);
        if (from >= 14) expect(await ids('desktop_unsaved_buffers', 'tab_id'), ['tab']);
        if (from >= 17) expect(await ids('conversations', 'id'), ['cv1']);
      });

      test('reads back the content a person wrote', () async {
        final tasks = await db.select(db.tasks).get();
        expect(tasks.single.title, 'Pay rent');
        final messages = await db.select(db.messages).get();
        expect(messages.single.content, 'hello there');
        if (from >= 2) {
          expect((await db.select(db.userMemories).get()).single.fact, 'I live in Cairo');
        }
      });

      test('removes only what its migration says it removes', () async {
        // Schema 13: an unsendable memory sync row (decimal id) goes; the UUID one and others stay.
        if (from >= 7 && from < 13) {
          // (schema 15 also queues health_records rows for the days it merges; not what is checked here)
          final rows = (await db.select(db.outboxEntries).get()).where((e) => e.targetTable != 'health_records');
          expect(rows.map((e) => e.recordId).toSet(), {_uuid, 't1'});
        }
        // Schema 16: terminal scrollback written before it was sealed is wiped, never migrated.
        if (from >= 12 && from < 16) {
          expect(await db.select(db.desktopTerminalState).get(), isEmpty);
        }
        if (from >= 16) {
          expect(await db.select(db.desktopTerminalState).get(), hasLength(1));
        }
        // Schema 18: the dead table is gone, whichever version it was dropped from.
        expect(await _tables(db), isNot(contains('agent_configurations')));
      });

      test('merges two health rows of one local day, once, from before schema 15', () async {
        final rows = await db.select(db.healthRecords).get();
        if (from < 15) {
          expect(rows, hasLength(1), reason: 'two rows of one day are merged by schema 15');
        } else {
          expect(rows, hasLength(2), reason: 'a database already at 15+ is not rekeyed again');
        }
      });

      test('seals plaintext rows only when upgrading from before schema 6', () async {
        final raw = await _rows(db, "SELECT content FROM messages WHERE id = 'm1'");
        final stored = raw.single['content']! as String;
        if (from < 6) {
          expect(stored, isNot('hello there'),
              reason: 'beforeOpen re-encrypts cleartext written before schema 6');
        } else {
          expect(stored, 'hello there', reason: 'a later database is left as it was');
        }
      });
    });
  }

  test('reopening at the current version changes nothing', () async {
    await writeVersion(_current);
    final first = AppDatabase.forTesting(NativeDatabase(file));
    final shape = await _shape(first);
    final health = await first.select(first.healthRecords).get();
    await first.close();

    final second = AppDatabase.forTesting(NativeDatabase(file));
    addTearDown(second.close);
    expect(await _shape(second), shape);
    expect(await _shape(second), freshShape);
    expect((await second.select(second.healthRecords).get()).map((r) => r.id),
        health.map((r) => r.id));
  });
}
