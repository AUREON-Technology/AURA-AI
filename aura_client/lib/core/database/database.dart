import 'package:flutter/foundation.dart';
import 'dart:convert';
import 'package:drift/drift.dart';
import 'package:uuid/uuid.dart';

import 'package:aura_client/core/database/connection/open_connection.dart';
import 'package:aura_client/core/database/health_day.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_payloads.dart';

part 'database.g.dart';

// ----------------------------------------------------
// Type Converters
// ----------------------------------------------------

class EncryptedTextConverter extends TypeConverter<String, String> {
  const EncryptedTextConverter();

  @override
  String fromSql(String fromDb) {
    return EncryptionService.decryptText(fromDb);
  }

  @override
  String toSql(String value) {
    return EncryptionService.encryptText(value);
  }
}

// ----------------------------------------------------
// DB Tables
// ----------------------------------------------------

class Tasks extends Table {
  TextColumn get id => text()();
  TextColumn get title => text().withLength(min: 1, max: 200).map(const EncryptedTextConverter())();
  TextColumn get description => text().map(const EncryptedTextConverter()).nullable()();
  TextColumn get priority => text()(); // low, medium, high
  DateTimeColumn get dueDate => dateTime().nullable()();
  BoolColumn get isCompleted => boolean()();
  TextColumn get googleTaskId => text().nullable()();
  TextColumn get category => text()(); // personal, academic, client, project
  // When the server alerts the person's phones, and daily / weekly / monthly (ADR-091).
  DateTimeColumn get remindAt => dateTime().nullable()();
  TextColumn get repeatRule => text().nullable()();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class CalendarEvents extends Table {
  TextColumn get id => text()();
  TextColumn get title => text().map(const EncryptedTextConverter())();
  TextColumn get description => text().map(const EncryptedTextConverter()).nullable()();
  DateTimeColumn get startTime => dateTime()();
  DateTimeColumn get endTime => dateTime()();
  TextColumn get googleEventId => text().nullable()();
  BoolColumn get isAllDay => boolean()();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class FinanceRecords extends Table {
  TextColumn get id => text()();
  TextColumn get type => text()(); // income, expense
  RealColumn get amount => real()();
  TextColumn get category => text()(); // e.g. food, studies, freelance, etc.
  TextColumn get description => text().map(const EncryptedTextConverter()).nullable()();
  DateTimeColumn get date => dateTime()();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class HealthRecords extends Table {
  TextColumn get id => text()();
  DateTimeColumn get recordDate => dateTime()();
  RealColumn get weight => real().nullable()();
  IntColumn get waterIntakeMl => integer()();
  IntColumn get sleepMinutes => integer()();
  IntColumn get caloriesConsumed => integer()();
  IntColumn get exerciseMinutes => integer()();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class Messages extends Table {
  TextColumn get id => text()();
  TextColumn get conversationId => text()();
  TextColumn get role => text()(); // user, assistant, system
  TextColumn get content => text().map(const EncryptedTextConverter())();
  TextColumn get modelUsed => text().nullable()();
  IntColumn get tokensUsed => integer().nullable()();
  DateTimeColumn get createdAt => dateTime()();
  // JSON-encoded List<String> of citation labels from the v3 kernel's
  // `citations`/`done` SSE frames (aura_core/kernel/kernel.py). Encrypted
  // like `content` since a citation label can reveal what a user searched
  // for.
  TextColumn get citationsJson => text().map(const EncryptedTextConverter()).nullable()();
  // JSON-encoded List<Map> of {name, arguments, settled} built from
  // `tool_calls` SSE frames as they arrive; `settled` flips to true when
  // the turn's `done` frame lands. Encrypted since tool arguments can
  // carry user-provided data.
  TextColumn get toolCallsJson => text().map(const EncryptedTextConverter()).nullable()();
  // Which persona (aura_core/prompts/library.py's AGENT_PROMPT_IDS)
  // actually answered this message, recorded at send time. Distinct from
  // `modelUsed` above, which this codebase already uses to store the
  // selected agent id rather than a model identifier -- left as-is to
  // avoid an unrelated cleanup; this column is the correctly-purposed one
  // for new code to read.
  TextColumn get agentId => text().nullable()();
  // Cursor-sync clock (AURA-014). Tombstones are not stored locally —
  // a pull row with `deleted_at` deletes this row, same as tasks.
  DateTimeColumn get updatedAt => dateTime().nullable()();
  // Server turn id from the stream `done` frame — required to POST feedback.
  TextColumn get turnId => text().nullable()();
  // Encrypted JSON: confidence, degraded, needs_confirmation, tainted,
  // guards_complete, revised, steps, correlation_id, usage.
  TextColumn get turnMetaJson => text().map(const EncryptedTextConverter()).nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

/// What a person sets on a chat: a title, a pin, an archive flag. The server's `conversations`
/// table (migration 0035), synced like every other personal table, so a rename or a pin made on
/// one device reaches the others.
///
/// A chat itself is not a row here either: it is the `conversationId` its [Messages] share, and
/// the chat list is derived from those. A row exists only once the person sets something.
///
/// [id] is the server's row id, minted on this device. Two devices that each create the row for
/// the same chat offline both mint one; the server keeps a single row per chat (its natural key
/// is `conversation_key`) and answers the second with its own id, which the sync applies by
/// replacing this device's copy (`SyncClient._applyConversations`). Hence [conversationId] is
/// unique rather than the key.
@DataClassName('ChatConversation')
class Conversations extends Table {
  TextColumn get id => text()();
  TextColumn get conversationId => text().unique()();
  // Null: the list names the chat after its first message.
  TextColumn get title => text().map(const EncryptedTextConverter()).nullable()();
  BoolColumn get pinned => boolean().withDefault(const Constant(false))();
  // Kept so a sync round trip does not lose it; no screen sets it yet.
  BoolColumn get archived => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class UserMemories extends Table {
  TextColumn get id => text()();
  TextColumn get fact => text().map(const EncryptedTextConverter())();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class Projects extends Table {
  TextColumn get id => text()();
  TextColumn get title => text().map(const EncryptedTextConverter())();
  TextColumn get description => text().map(const EncryptedTextConverter()).nullable()();
  TextColumn get status => text()(); // active, completed, archived, on_hold
  DateTimeColumn get targetDate => dateTime().nullable()();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class Goals extends Table {
  TextColumn get id => text()();
  TextColumn get title => text().map(const EncryptedTextConverter())();
  TextColumn get description => text().map(const EncryptedTextConverter()).nullable()();
  TextColumn get projectId => text().nullable()();
  TextColumn get category => text().nullable()();
  TextColumn get status => text()(); // active, achieved, abandoned
  TextColumn get priority => text()(); // low, medium, high
  DateTimeColumn get targetDate => dateTime().nullable()();
  IntColumn get progressPct => integer().withDefault(const Constant(0))();
  DateTimeColumn get createdAt => dateTime()();
  BoolColumn get isSynced => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

class PendingDeletes extends Table {
  TextColumn get recordId => text()();
  TextColumn get targetTable => text()();
  DateTimeColumn get deletedAt => dateTime()();

  @override
  Set<Column> get primaryKey => {recordId, targetTable};
}

class LearningLogs extends Table {
  TextColumn get id => text()();
  TextColumn get prompt => text().map(const EncryptedTextConverter())();
  TextColumn get response => text().map(const EncryptedTextConverter())();
  IntColumn get rating => integer()(); // e.g. 1 to 5, or thumbs up/down
  TextColumn get correction => text().nullable()();
  TextColumn get modelUsed => text().nullable()();
  DateTimeColumn get createdAt => dateTime()();

  @override
  Set<Column> get primaryKey => {id};
}

class OfflineModelWeights extends Table {
  TextColumn get id => text()(); // e.g. phi-3, qwen-7b, llama-8b
  TextColumn get modelName => text()();
  TextColumn get sizeBytes => text()();
  TextColumn get localPath => text().nullable()();
  BoolColumn get isDownloaded => boolean().withDefault(const Constant(false))();
  BoolColumn get isActive => boolean().withDefault(const Constant(false))();
  DateTimeColumn get updatedAt => dateTime()();

  @override
  Set<Column> get primaryKey => {id};
}

/// V2 generalized mutation queue (Doc/V2_BLUEPRINT.md section 5). Replaces the
/// per-table `isSynced` boolean + `PendingDeletes` combo: every create/
/// update/delete of a syncable record enqueues one row here, encoding the
/// full mutation (table, op, id, JSON payload matching the backend's
/// Postgres column names, and the client's clock at mutation time for LWW).
/// `SyncClient.push()` drains this table in one batched call to
/// `POST /api/v3/sync` instead of five bespoke per-table HTTP loops.
class OutboxEntries extends Table {
  TextColumn get id => text()();
  TextColumn get targetTable => text()();
  TextColumn get recordId => text()();
  TextColumn get operation => text()(); // "upsert" | "delete"
  TextColumn get payloadJson => text().nullable()();
  DateTimeColumn get clientUpdatedAt => dateTime()();
  DateTimeColumn get createdAt => dateTime()();

  /// Failed pushes of this one mutation. At [kMaxOutboxAttempts] the row is
  /// *parked*: kept (so nothing is lost and the count is visible) but no
  /// longer sent, so one bad row can no longer hold up every other change
  /// (audit F-11). A server `error` marked non-retryable parks it at once.
  IntColumn get attempts => integer().withDefault(const Constant(0))();

  /// The server's `detail` for the last failure, for diagnosis.
  TextColumn get lastError => text().nullable()();

  @override
  Set<Column> get primaryKey => {id};
}

/// Pushes of one outbox row before it is parked (see [OutboxEntries.attempts]).
const int kMaxOutboxAttempts = 5;

/// Small key/value store for sync bookkeeping -- currently just the last
/// server cursor returned by `GET /api/v3/sync`, so the next pull only
/// requests what changed since then.
class SyncMetadata extends Table {
  TextColumn get key => text()();
  TextColumn get value => text()();

  @override
  Set<Column> get primaryKey => {key};
}

class TelemetryLogs extends Table {
  TextColumn get id => text()();
  TextColumn get eventType => text()(); // request, failover, error, rating
  RealColumn get latencyMs => real()();
  TextColumn get agentUsed => text()();
  TextColumn get modelUsed => text()();
  BoolColumn get isOffline => boolean()();
  TextColumn get errorMessage => text().nullable()();
  IntColumn get feedbackRating => integer().nullable()();
  DateTimeColumn get createdAt => dateTime()();

  @override
  Set<Column> get primaryKey => {id};
}

// ----------------------------------------------------
// Desktop IDE Tables (local-only, not synced)
// ----------------------------------------------------

class DesktopWorkspaces extends Table {
  TextColumn get id => text()();
  TextColumn get rootPath => text()();
  TextColumn get displayName => text()();
  DateTimeColumn get lastOpenedAt => dateTime()();

  @override
  Set<Column> get primaryKey => {id};
}

/// Hot exit (M8.8): the text of an editor tab with unsaved changes, so killing the app, a crash
/// or a power cut does not lose them. Local only, like every other `Desktop*` table -- never
/// synced. Written about a second after the last keystroke, dropped when the tab is saved or its
/// changes are discarded, read back when the workspace opens again (`EditorNotifier`).
///
/// [contentEnc] is the buffer sealed with [EncryptionService.encryptText]: an unsaved buffer is
/// user content (a half-edited `.env` is a credential), so it is never stored in the clear.
/// [baseHash] is the SHA-256 of the file as it was on disk when the buffer was loaded, so a
/// restore can tell the user the file has changed underneath their unsaved edits.
class DesktopUnsavedBuffers extends Table {
  TextColumn get workspaceId => text()();
  TextColumn get tabId => text()();
  TextColumn get path => text()();
  TextColumn get contentEnc => text()();
  TextColumn get baseHash => text().nullable()();
  DateTimeColumn get updatedAt => dateTime()();

  @override
  Set<Column> get primaryKey => {workspaceId, tabId};
}

class DesktopEditorState extends Table {
  TextColumn get workspaceId => text()();
  TextColumn get openTabsJson => text()();
  TextColumn get activeTabPath => text().nullable()();
  RealColumn get sidebarWidth => real().nullable()();
  RealColumn get agentPanelWidth => real().nullable()();
  RealColumn get bottomPanelHeight => real().nullable()();

  @override
  Set<Column> get primaryKey => {workspaceId};
}

class DesktopTerminalState extends Table {
  TextColumn get workspaceId => text()();
  TextColumn get sessionsJson => text()();

  @override
  Set<Column> get primaryKey => {workspaceId};
}

class DesktopLayoutState extends Table {
  TextColumn get workspaceId => text()();
  TextColumn get windowGeometryJson => text()();
  TextColumn get panelVisibilityJson => text()();

  @override
  Set<Column> get primaryKey => {workspaceId};
}

class DesktopAgentState extends Table {
  TextColumn get workspaceId => text()();
  TextColumn get agentStateJson => text()();

  @override
  Set<Column> get primaryKey => {workspaceId};
}

// ----------------------------------------------------
// Database Connection & Class
// ----------------------------------------------------

@DriftDatabase(tables: [Tasks, CalendarEvents, FinanceRecords, HealthRecords, Messages, Conversations, UserMemories, Projects, Goals, PendingDeletes, LearningLogs, OfflineModelWeights, TelemetryLogs, OutboxEntries, SyncMetadata, DesktopWorkspaces, DesktopEditorState, DesktopTerminalState, DesktopLayoutState, DesktopAgentState, DesktopUnsavedBuffers])
class AppDatabase extends _$AppDatabase {
  AppDatabase() : super(openConnection());

  /// In-memory / test executor. Production uses [openConnection].
  AppDatabase.forTesting(super.e);

  /// The clock [enqueueOutbox] stamps rows with. A test sets it to a fixed
  /// instant to reproduce two writes landing on the same clock tick, which
  /// Windows' coarse `DateTime.now()` produces in practice.
  @visibleForTesting
  DateTime Function() outboxClock = DateTime.now;

  static const Uuid _outboxIds = Uuid();

  @override
  int get schemaVersion => 19;

  Future<List<TelemetryLog>> getTelemetry() => select(telemetryLogs).get();
  Future<void> insertTelemetry(TelemetryLogsCompanion log) => into(telemetryLogs).insert(log);
  Stream<List<TelemetryLog>> watchTelemetry() => (select(telemetryLogs)
        ..orderBy([(t) => OrderingTerm(expression: t.createdAt, mode: OrderingMode.desc)])
        ..limit(50))
      .watch();

  /// Enqueues one mutation for the next `SyncClient.push()`. [payload] must
  /// use the backend's Postgres column names (see
  /// infrastructure/db/models.py) -- callers are responsible for encrypting
  /// any sensitive field with [EncryptionService.encryptText] before
  /// putting it in the map, since the server only ever stores ciphertext.
  Future<void> enqueueOutbox({
    required String table,
    required String recordId,
    required String operation,
    Map<String, dynamic>? payload,
  }) async {
    final now = outboxClock();
    await into(outboxEntries).insert(
      OutboxEntriesCompanion.insert(
        // The key used to end in the microsecond timestamp. Windows' clock can
        // return the same microsecond for back-to-back calls, so two writes to
        // one record (save, then forget) collided on the primary key and the
        // second change was lost. The key is local only -- the server is sent
        // `recordId` -- so a random suffix is safe; the prefix is kept for
        // readability when inspecting the table.
        id: '${table}_${recordId}_${_outboxIds.v4()}',
        targetTable: table,
        recordId: recordId,
        operation: operation,
        payloadJson: Value(payload != null ? jsonEncode(payload) : null),
        clientUpdatedAt: now,
        createdAt: now,
      ),
    );
  }

  /// Outbox rows still being sent, oldest first. Parked rows are left out.
  ///
  /// `createdAt` is stored in whole seconds, so a save and the delete that
  /// undoes it often tie. SQL leaves the order of ties undefined; SQLite
  /// happens to return them in insertion order today, and `rowid` makes that a
  /// guarantee, so a record's changes always reach the server in the order
  /// they were made.
  Future<List<OutboxEntry>> pendingOutbox() {
    return (select(outboxEntries)
          ..where((t) => t.attempts.isSmallerThanValue(kMaxOutboxAttempts))
          ..orderBy([
            (t) => OrderingTerm(expression: t.createdAt),
            (t) => OrderingTerm(expression: t.rowId),
          ]))
        .get();
  }

  /// Gives every parked outbox row its attempts back, so the next push sends it again: the person
  /// pressed Try again on the "changes haven't reached the server" banner. One the server refuses
  /// again is parked again.
  Future<void> retryParkedOutbox() async {
    await (update(outboxEntries)..where((t) => t.attempts.isBiggerOrEqualValue(kMaxOutboxAttempts)))
        .write(const OutboxEntriesCompanion(attempts: Value(0)));
  }

  /// Number of parked outbox rows: changes this device holds that the server
  /// keeps refusing. Shown by the sync indicator instead of a silent "Synced".
  Stream<int> watchParkedOutboxCount() {
    final count = outboxEntries.id.count();
    final query = selectOnly(outboxEntries)
      ..addColumns([count])
      ..where(outboxEntries.attempts.isBiggerOrEqualValue(kMaxOutboxAttempts));
    return query.map((row) => row.read(count) ?? 0).watchSingle();
  }

  /// Moves every health record onto its calendar day's UTC midnight (F4), once, on upgrade.
  ///
  /// Rows written before F4 are keyed on local midnight; rows pulled from the server on UTC
  /// midnight. Where both exist for one day (the assistant logged it, then so did the user) they
  /// become one row: the one already on the key -- the server's -- keeps the day, each counter
  /// takes the larger of the two (they are day totals, so adding them could double-count), and
  /// weight the most recently updated value. The server is told the same: the merged-away row is
  /// deleted and every re-keyed row re-sent. [localOffset] is for tests; otherwise each row's
  /// own offset on this device is used.
  @visibleForTesting
  Future<void> rekeyHealthDays({Duration? localOffset}) async {
    DateTime touched(HealthRecord r) => r.updatedAt ?? r.createdAt;
    final byDay = <DateTime, List<HealthRecord>>{};
    for (final row in await select(healthRecords).get()) {
      byDay.putIfAbsent(healthDayOfInstant(row.recordDate, localOffset: localOffset), () => []).add(row);
    }
    for (final MapEntry(key: day, value: group) in byDay.entries) {
      if (group.length == 1 && group.single.recordDate.isAtSameMomentAs(day)) continue;
      group.sort((a, b) => touched(b).compareTo(touched(a)));
      final keeper = group.firstWhere((r) => r.recordDate.isAtSameMomentAs(day), orElse: () => group.first);
      int most(int Function(HealthRecord r) field) => group.map(field).reduce((a, b) => a > b ? a : b);
      for (final other in group.where((r) => r.id != keeper.id)) {
        await (delete(healthRecords)..where((t) => t.id.equals(other.id))).go();
        await enqueueOutbox(table: 'health_records', recordId: other.id, operation: 'delete');
      }
      await (update(healthRecords)..where((t) => t.id.equals(keeper.id))).write(HealthRecordsCompanion(
        recordDate: Value(day),
        weight: Value(group.map((r) => r.weight).firstWhere((w) => w != null, orElse: () => null)),
        waterIntakeMl: Value(most((r) => r.waterIntakeMl)),
        sleepMinutes: Value(most((r) => r.sleepMinutes)),
        caloriesConsumed: Value(most((r) => r.caloriesConsumed)),
        exerciseMinutes: Value(most((r) => r.exerciseMinutes)),
        isSynced: const Value(false),
      ));
      final merged = await (select(healthRecords)..where((t) => t.id.equals(keeper.id))).getSingle();
      await enqueueOutbox(
        table: 'health_records',
        recordId: keeper.id,
        operation: 'upsert',
        payload: SyncPayloads.healthRecord(merged),
      );
    }
  }

  Future<String?> getSyncCursor() async {
    final row = await (select(syncMetadata)..where((t) => t.key.equals('cursor'))).getSingleOrNull();
    return row?.value;
  }

  Future<void> setSyncCursor(String cursor) async {
    await into(syncMetadata).insertOnConflictUpdate(
      SyncMetadataCompanion.insert(key: 'cursor', value: cursor),
    );
  }

  /// Discards the synced rows the server told this device to rebuild (`resync_required`: the server
  /// purged old tombstones while this device was offline, so a delete it never heard of may be
  /// missing from its pull for good) and the sync cursor, so the next pull is a full one.
  ///
  /// A row with a change still waiting in the outbox, or a delete waiting in [pendingDeletes], is
  /// kept: that is the person's unsynced work, and the push that follows sends it. Everything else
  /// is replaced by what the full pull returns, which is what removes the rows deleted elsewhere.
  Future<void> resetSyncedRowsForResync() async {
    await transaction(() async {
      final pending = <String, Set<String>>{};
      for (final e in await select(outboxEntries).get()) {
        pending.putIfAbsent(e.targetTable, () => {}).add(e.recordId);
      }
      for (final d in await select(pendingDeletes).get()) {
        pending.putIfAbsent(d.targetTable, () => {}).add(d.recordId);
      }
      Future<void> clear<T extends Table, D>(TableInfo<T, D> table, String name, Expression<String> Function(T) id) async {
        final keep = pending[name] ?? const <String>{};
        await (delete(table)..where((t) => id(t).isNotIn(keep))).go();
      }

      await clear(tasks, 'tasks', (t) => t.id);
      await clear(calendarEvents, 'calendar_events', (t) => t.id);
      await clear(financeRecords, 'finance_records', (t) => t.id);
      await clear(healthRecords, 'health_records', (t) => t.id);
      await clear(messages, 'messages', (t) => t.id);
      await clear(conversations, 'conversations', (t) => t.id);
      await clear(userMemories, 'memories', (t) => t.id);
      await clear(projects, 'projects', (t) => t.id);
      await clear(goals, 'goals', (t) => t.id);
      await (delete(syncMetadata)..where((t) => t.key.equals('cursor'))).go();
    });
  }

  /// Removes everything that belongs to the signed-in account, for sign-out.
  ///
  /// Local tables carry no user column and the outbox and sync cursor are
  /// global, so without this the next account to sign in on this device
  /// would see the previous one's tasks, finance, health, chats and
  /// memories; its first push would upload the previous account's unsynced
  /// rows as its own; and its first pull would start from the previous
  /// account's cursor and skip its own older data.
  ///
  /// Kept: downloaded offline model weights and local telemetry, which
  /// describe the device rather than the person.
  Future<void> wipeUserData() async {
    await transaction(() async {
      await delete(tasks).go();
      await delete(calendarEvents).go();
      await delete(financeRecords).go();
      await delete(healthRecords).go();
      await delete(messages).go();
      await delete(conversations).go();
      await delete(userMemories).go();
      await delete(projects).go();
      await delete(goals).go();
      await delete(learningLogs).go();
      await delete(pendingDeletes).go();
      await delete(outboxEntries).go();
      await delete(syncMetadata).go();
      // Unsaved editor buffers are the user's content, and sealed with the data key forgotten
      // below, so they could not be read back by the next account anyway.
      await delete(desktopUnsavedBuffers).go();
    });
    // The account data key belongs to the account too (ADR-032).
    await EncryptionService.forgetDataKeys();
  }

  /// Watermark for the Notification Center's unread badge -- reuses the
  /// same key/value table as the sync cursor rather than adding a
  /// dedicated table for one timestamp.
  Future<DateTime?> getNotificationsLastRead() async {
    final row = await (select(syncMetadata)..where((t) => t.key.equals('notifications_last_read'))).getSingleOrNull();
    return row != null ? DateTime.tryParse(row.value) : null;
  }

  Future<void> setNotificationsLastRead(DateTime time) async {
    await into(syncMetadata).insertOnConflictUpdate(
      SyncMetadataCompanion.insert(key: 'notifications_last_read', value: time.toIso8601String()),
    );
  }

  /// True when this device has lost the key its local rows are sealed with:
  /// a raw legacy `gcm:` value the device key cannot open.
  ///
  /// Reads raw column values, not decrypted ones. It used to flag any row
  /// whose *decrypted* text still started with `gcm:` -- which is also what a
  /// row pulled from another device looks like (that device's ciphertext,
  /// stored inside this device's own readable wrapper), so a second device
  /// wiped its local data on start (ADR-032). A `gcm2` value whose account
  /// data key is not on this device yet is not loss either: that key is
  /// fetched again from the server on the next sync.
  @visibleForTesting
  Future<bool> hasUnreadableLocalCiphertext() async {
    const probes = {
      'messages': 'content',
      'tasks': 'title',
      'projects': 'title',
      'goals': 'title',
      'learning_logs': 'prompt',
    };
    try {
      for (final probe in probes.entries) {
        final rows = await customSelect(
          'SELECT ${probe.value} AS v FROM ${probe.key} LIMIT 5',
        ).get();
        if (rows.any((r) => EncryptionService.isLocalKeyLoss(r.readNullable<String>('v')))) {
          return true;
        }
      }
    } catch (e) {
      debugPrint("[Database] Integrity check encountered error: $e");
    }
    return false;
  }

  /// `Migrator.addColumn`, skipped when the column is already there.
  ///
  /// `createTable` builds a table with every column the *current* schema has, so a step that
  /// created a table (2: user_memories, 7: outbox_entries) is followed by later steps that add
  /// columns to it (6, 13) -- which collide on a database upgrading from before the table existed:
  /// "duplicate column name", the open fails and the app cannot start (KAN-86).
  Future<void> _addColumnIfMissing(Migrator m, TableInfo table, GeneratedColumn column) async {
    final existing = await customSelect('PRAGMA table_info("${table.actualTableName}")').get();
    if (existing.any((row) => row.read<String>('name') == column.name)) return;
    await m.addColumn(table, column);
  }

  @override
  MigrationStrategy get migration => MigrationStrategy(
        onCreate: (m) async {
          await m.createAll();
        },
        onUpgrade: (m, from, to) async {
          if (from < 2) {
            await m.createTable(userMemories);
          }
          if (from < 3) {
            await _addColumnIfMissing(m, tasks, tasks.isSynced);
            await _addColumnIfMissing(m, tasks, tasks.updatedAt);
            
            await _addColumnIfMissing(m, calendarEvents, calendarEvents.isSynced);
            await _addColumnIfMissing(m, calendarEvents, calendarEvents.updatedAt);
            
            await _addColumnIfMissing(m, financeRecords, financeRecords.isSynced);
            await _addColumnIfMissing(m, financeRecords, financeRecords.updatedAt);
            
            await _addColumnIfMissing(m, healthRecords, healthRecords.isSynced);
            await _addColumnIfMissing(m, healthRecords, healthRecords.updatedAt);
            
            await m.createTable(pendingDeletes);
          }
          if (from < 4) {
            await m.createTable(learningLogs);
            await m.createTable(offlineModelWeights);
          }
          if (from < 5) {
            await m.createTable(telemetryLogs);
          }
          if (from < 6) {
            await _addColumnIfMissing(m, userMemories, userMemories.isSynced);
            await _addColumnIfMissing(m, userMemories, userMemories.updatedAt);
          }
          if (from < 7) {
            await m.createTable(outboxEntries);
            await m.createTable(syncMetadata);
          }
          if (from < 8) {
            await _addColumnIfMissing(m, messages, messages.citationsJson);
            await _addColumnIfMissing(m, messages, messages.toolCallsJson);
            await _addColumnIfMissing(m, messages, messages.agentId);
          }
          if (from < 9) {
            await _addColumnIfMissing(m, messages, messages.updatedAt);
          }
          if (from < 10) {
            await _addColumnIfMissing(m, messages, messages.turnId);
            await _addColumnIfMissing(m, messages, messages.turnMetaJson);
          }
          if (from < 11) {
            await m.createTable(projects);
            await m.createTable(goals);
          }
          if (from < 12) {
            await m.createTable(desktopWorkspaces);
            await m.createTable(desktopEditorState);
            await m.createTable(desktopTerminalState);
            await m.createTable(desktopLayoutState);
            await m.createTable(desktopAgentState);
          }
          if (from < 13) {
            await _addColumnIfMissing(m, outboxEntries, outboxEntries.attempts);
            await _addColumnIfMissing(m, outboxEntries, outboxEntries.lastError);
            // Memory rows queued before F-13 have a decimal hash for an id and
            // a `content_enc` key: the server can never accept them, and they
            // would sit parked in the "not synced" count forever. The memory
            // itself lives in the server's memory store (POST /api/v3/memory);
            // these were only its encrypted sync copy.
            await customStatement(
              "DELETE FROM outbox_entries WHERE target_table = 'memories' "
              "AND record_id NOT LIKE '________-____-____-____-____________'",
            );
          }
          if (from < 14) {
            await m.createTable(desktopUnsavedBuffers);
          }
          if (from < 15) {
            await rekeyHealthDays();
          }
          if (from < 16) {
            // Terminal scrollback is stored sealed from now on (terminal readiness D-1). Rows written
            // before that hold the user's terminal output in the clear, which routinely includes
            // secrets; they are wiped rather than migrated -- a restored terminal is a nicety, a
            // plaintext copy of `printenv` is not. The table keeps its shape: only what is written
            // into `sessions_json` changed.
            await customStatement('DELETE FROM desktop_terminal_state');
          }
          if (from < 17) {
            await m.createTable(conversations);
          }
          if (from < 18) {
            // `agent_configurations` held per-persona custom system instructions that nothing ever
            // read or sent: the backend takes a persona's prompt from its own registry, and the
            // repository over this table had no caller (agent audit F13). Dropped rather than kept
            // as an orphan table; the rows were never used by any feature. IF EXISTS: a database
            // that never had the table (created fresh at 17+) has nothing to drop.
            await customStatement('DROP TABLE IF EXISTS agent_configurations');
          }
          if (from < 19) {
            await _addColumnIfMissing(m, tasks, tasks.remindAt);
            await _addColumnIfMissing(m, tasks, tasks.repeatRule);
          }
        },
        beforeOpen: (details) async {
          // Perform a decryption integrity check (detect key mismatch/loss from backup restore)
          var needsReset = await hasUnreadableLocalCiphertext();
          if (needsReset && await EncryptionService.tryRestoreBackupKey()) {
            needsReset = await hasUnreadableLocalCiphertext();
            if (!needsReset) {
              await EncryptionService.persistCurrentKey();
              debugPrint("[Database] Decryption restored via encryption-key backup. No wipe.");
            } else {
              EncryptionService.revertBackupKeyRestore();
              debugPrint("[Database] Backup encryption key also failed to decrypt rows.");
            }
          }

          if (needsReset) {
            debugPrint(
              "[Database] Decryption key mismatch or key loss detected. "
              "Clearing unreadable content tables and the sync cursor; preserving "
              "outboxEntries, pendingDeletes and the other syncMetadata keys so unsynced "
              "mutations are not destroyed.",
            );
            await transaction(() async {
              await delete(tasks).go();
              await delete(calendarEvents).go();
              await delete(financeRecords).go();
              await delete(healthRecords).go();
              await delete(messages).go();
              await delete(conversations).go();
              await delete(userMemories).go();
              await delete(projects).go();
              await delete(goals).go();
              await delete(learningLogs).go();
              await delete(offlineModelWeights).go();
              await delete(telemetryLogs).go();
              // The cursor says "this device has everything up to here". After the wipe it has
              // nothing, and an incremental pull from the old cursor would never bring the
              // cleared history back (F3). Only the cursor goes: the other keys in this table
              // (the notifications watermark) describe the device, not the cleared rows.
              await (delete(syncMetadata)..where((t) => t.key.equals('cursor'))).go();
            });
            debugPrint("[Database] Unreadable content tables cleared. Outbox kept; next pull is a full one.");
          }

          if (details.versionBefore != null && details.versionBefore! < 6) {
            // Re-encrypt existing cleartext rows transparently
            try {
              final allMessages = await select(messages).get();
              for (final msg in allMessages) {
                await update(messages).replace(msg);
              }
              final allLogs = await select(learningLogs).get();
              for (final log in allLogs) {
                await update(learningLogs).replace(log);
              }
            } catch (e) {
              debugPrint("[DatabaseMigration] Error encrypting existing tables: $e");
            }
          }
        },
      );
}
