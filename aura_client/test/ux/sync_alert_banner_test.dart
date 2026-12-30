/// Phase 11: `AuraSyncStatusView` can only show sync state where a screen has
/// chrome to hold a pill, and chat is the only one that does. So on Tasks,
/// Finance or Calendar a change the server refused looked exactly like a
/// change that saved.
///
/// These cover the shell-level banner that closes that gap, and the two
/// properties that keep it from becoming noise: it is silent when there is
/// nothing to say, and it says the work is safe locally rather than just
/// raising an alarm.
library;

import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/sync/sync_alert_banner.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/sync/sync_engine.dart';

class _Sync extends SyncEngine {
  int syncs = 0;

  @override
  SyncState build() => SyncState.synced;

  @override
  Future<void> synchronize() async => syncs++;
}

void main() {
  Future<void> pump(
    WidgetTester tester, {
    required int parked,
  }) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          parkedOutboxCountProvider.overrideWith((ref) => Stream.value(parked)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          home: Scaffold(body: const SyncAlertBanner()),
        ),
      ),
    );
    await tester.pump();
    await tester.pump();
  }

  testWidgets('says nothing at all when everything has reached the server',
      (tester) async {
    // Permanent chrome that usually reads "fine" is chrome people stop seeing.
    await pump(tester, parked: 0);
    expect(find.byType(AuraBanner), findsNothing);
    expect(tester.getSize(find.byType(SyncAlertBanner)), Size.zero);
  });

  testWidgets('counts the changes, and says where they are', (tester) async {
    await pump(tester, parked: 3);
    expect(find.byType(AuraBanner), findsOneWidget);
    expect(
      find.textContaining("3 changes haven't reached the server"),
      findsOneWidget,
    );
    // The reassurance matters as much as the alarm: the work is not lost.
    expect(find.textContaining('saved on this device'), findsOneWidget);
  });

  testWidgets('reads singular for one change', (tester) async {
    await pump(tester, parked: 1);
    expect(find.textContaining("1 change hasn't reached"), findsOneWidget);
  });

  testWidgets('announces itself as a live region, in full sentences',
      (tester) async {
    await pump(tester, parked: 2);
    final semantics = tester
        .widgetList<Semantics>(find.byType(Semantics))
        .firstWhere((s) => s.properties.liveRegion == true);
    // The visible copy uses contractions; the announced copy does not, since
    // "haven't" read aloud is worse than "have not".
    expect(semantics.properties.label, '2 changes have not reached the server. '
        'They are saved on this device.');
  });

  testWidgets('Try again gives the refused changes their attempts back and syncs at once', (tester) async {
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    addTearDown(db.close);
    final sync = _Sync();
    await tester.runAsync(() async {
      for (final (id, attempts) in [('parked', kMaxOutboxAttempts), ('waiting', 2)]) {
        await db.into(db.outboxEntries).insert(OutboxEntriesCompanion.insert(
              id: id,
              targetTable: 'tasks',
              recordId: id,
              operation: 'upsert',
              clientUpdatedAt: DateTime(2026, 12, 30),
              createdAt: DateTime(2026, 12, 30),
              attempts: Value(attempts),
            ));
      }
    });
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          syncEngineProvider.overrideWith(() => sync),
          parkedOutboxCountProvider.overrideWith((ref) => Stream.value(1)),
        ],
        child: MaterialApp(theme: AuraThemeV2.dark, home: const Scaffold(body: SyncAlertBanner())),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Try again'));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    final rows = await tester.runAsync(() => db.select(db.outboxEntries).get());
    expect({for (final row in rows!) row.id: row.attempts}, {'parked': 0, 'waiting': 2});
    expect(sync.syncs, 1);
  });

  group('AuraBanner', () {
    testWidgets('is not dismissible — the condition outlives the dismissal',
        (tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: AuraThemeV2.dark,
        home: const Scaffold(
          body: AuraBanner(icon: Icons.warning_amber, message: 'Something is up'),
        ),
      ));
      // No close affordance: a banner the user can silence while the problem
      // is still true is a problem they have been invited to forget.
      expect(find.byIcon(Icons.close), findsNothing);
      expect(find.byType(IconButton), findsNothing);
    });

    testWidgets('an action with no callback is not rendered', (tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: AuraThemeV2.dark,
        home: const Scaffold(
          body: AuraBanner(
            icon: Icons.warning_amber,
            message: 'Something is up',
            actionLabel: 'Ghost',
          ),
        ),
      ));
      expect(find.text('Ghost'), findsNothing);
    });
  });
}
