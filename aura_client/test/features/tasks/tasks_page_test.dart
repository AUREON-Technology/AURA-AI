/// Tasks (simpler app, step 6): one page, grouped by when a task is due, with a sheet that makes,
/// changes and deletes one.
library;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/tasks/data/task_repository.dart';
import 'package:aura_client/features/tasks/domain/task_when.dart';
import 'package:aura_client/features/tasks/presentation/tasks_page.dart';
import 'package:aura_client/features/tasks/presentation/tasks_view_model.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

Task _task(String id, {DateTime? due, bool done = false, DateTime? made, DateTime? changed}) => Task(
      id: id,
      title: id,
      priority: 'high',
      category: 'client',
      dueDate: due,
      isCompleted: done,
      createdAt: made ?? DateTime(2026, 12, 1),
      updatedAt: changed,
      isSynced: true,
    );

void main() {
  setUpAll(() async {
    await initializeDateFormatting();
    await EncryptionService.init();
  });

  // A Wednesday, in the afternoon.
  final now = DateTime(2026, 12, 30, 15);

  group('when a task is due', () {
    test('groups: a day with no time is late only once it has passed', () {
      for (final (due, group) in [
        (DateTime(2026, 12, 29), TaskGroup.overdue),
        (DateTime(2026, 12, 30), TaskGroup.today),
        (DateTime(2026, 12, 30, 14), TaskGroup.overdue),
        (DateTime(2026, 12, 30, 18), TaskGroup.today),
        (DateTime(2026, 12, 31), TaskGroup.thisWeek),
        (DateTime(2027, 1, 5, 23), TaskGroup.thisWeek),
        (DateTime(2027, 1, 6), TaskGroup.later),
        (null, TaskGroup.noDate),
      ]) {
        expect(taskGroupOf(_task('t', due: due), now), group, reason: '$due');
      }
      expect(taskGroupOf(_task('t', due: DateTime(2026, 12, 1), done: true), now), TaskGroup.done);
    });

    test('said as the weekday within a week, as the date beyond it, and only the time today', () {
      String? said(DateTime due, {bool today = false}) => dueLabel(due, now, locale: 'en', inToday: today);
      expect(said(DateTime(2026, 12, 31)), 'Thursday');
      expect(said(DateTime(2026, 12, 31, 16)), matches(RegExp(r'^Thursday, 4:00\s?PM$')));
      expect(said(DateTime(2027, 1, 12)), 'Jan 12, 2027');
      expect(said(DateTime(2026, 12, 28)), 'Dec 28, 2026');
      expect(said(DateTime(2026, 12, 30), today: true), isNull);
      expect(said(DateTime(2026, 12, 30, 18), today: true), matches(RegExp(r'^6:00\s?PM$')));
    });

    test('the groups come in order, soonest first, the newest finished one first, and none is empty', () {
      final groups = groupTasks([
        _task('later', due: DateTime(2027, 3, 1)),
        _task('sat', due: DateTime(2027, 1, 2)),
        _task('old', done: true, changed: DateTime(2026, 12, 1)),
        _task('thu', due: DateTime(2026, 12, 31)),
        _task('new', done: true, changed: DateTime(2026, 12, 29)),
      ], now);
      expect(groups.keys, [TaskGroup.thisWeek, TaskGroup.later, TaskGroup.done]);
      expect(groups[TaskGroup.thisWeek]!.map((t) => t.id), ['thu', 'sat']);
      expect(groups[TaskGroup.done]!.map((t) => t.id), ['new', 'old']);
    });
  });

  group('the page', () {
    late AppDatabase db;
    setUp(() => db = AppDatabase.forTesting(NativeDatabase.memory()));
    tearDown(() => db.close());

    Future<void> pump(WidgetTester tester, {Locale locale = const Locale('en'), List<Task>? tasks, Object? error}) async {
      tester.view.physicalSize = const Size(400, 1400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(ProviderScope(
        retry: (_, _) => null,
        overrides: [
          databaseProvider.overrideWithValue(db),
          if (error != null) tasksStreamProvider.overrideWith((ref) => Stream.error(error)),
          if (tasks != null) tasksStreamProvider.overrideWith((ref) => Stream.value(tasks)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.light,
          locale: locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const TasksPage(),
        ),
      ));
      await tester.pumpAndSettle();
    }

    Future<void> unmount(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump(const Duration(milliseconds: 1));
    }

    testWidgets('empty: says how to add one, and the button adds it', (tester) async {
      await pump(tester);
      expect(find.text(_en.tasksEmptyTitle), findsOneWidget);
      await tester.tap(find.widgetWithText(AuraButton, _en.tasksNew));
      await tester.pumpAndSettle();
      // Nothing is saved without a title.
      await tester.tap(find.byKey(const ValueKey('task-save')));
      await tester.pump();
      expect(find.text(_en.tasksTitleRequired), findsOneWidget);

      await tester.enterText(find.byKey(const ValueKey('task-title')), '  Call the bank ');
      await tester.tap(find.byKey(const ValueKey('task-save')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('task-sheet')), findsNothing);
      expect(find.text('Call the bank'), findsOneWidget);
      expect(find.text(_en.tasksGroupNoDate), findsOneWidget);
      final saved = (await db.select(db.tasks).get()).single;
      expect((saved.title, saved.description, saved.dueDate), ('Call the bank', null, null));
      await unmount(tester);
    });

    testWidgets('a tap opens the task; what is changed is saved, and the rest of it stays', (tester) async {
      await db.into(db.tasks).insert(_task('Rent', due: DateTime.now().add(const Duration(days: 40))));
      await pump(tester);
      await tester.tap(find.text('Rent'));
      await tester.pumpAndSettle();
      expect(find.text(_en.tasksEdit), findsOneWidget);
      await tester.enterText(find.byKey(const ValueKey('task-title')), 'Send the rent letter');
      await tester.enterText(find.byKey(const ValueKey('task-note')), 'By post');
      await tester.tap(find.byKey(const ValueKey('task-date-clear')));
      await tester.pump();
      expect(find.byKey(const ValueKey('task-time')), findsNothing, reason: 'a time needs a day');
      await tester.tap(find.byKey(const ValueKey('task-save')));
      await tester.pumpAndSettle();
      final saved = (await db.select(db.tasks).get()).single;
      expect((saved.title, saved.description, saved.dueDate), ('Send the rent letter', 'By post', null));
      expect((saved.category, saved.priority, saved.isCompleted), ('client', 'high', false));
      final queued = await db.select(db.outboxEntries).get();
      expect(queued.map((e) => (e.recordId, e.operation)), contains(('Rent', 'upsert')));
      await unmount(tester);
    });

    testWidgets('the day is picked, then the time; the time can be taken off again', (tester) async {
      await pump(tester);
      await tester.tap(find.byKey(const ValueKey('tasks-add')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('task-date')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      expect(find.text(_en.tasksAnyTime), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('task-time')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      expect(find.text(_en.tasksAnyTime), findsNothing);
      await tester.tap(find.byKey(const ValueKey('task-time-clear')));
      await tester.pump();
      expect(find.text(_en.tasksAnyTime), findsOneWidget);
      await tester.enterText(find.byKey(const ValueKey('task-title')), 'Train');
      await tester.tap(find.byKey(const ValueKey('task-save')));
      await tester.pumpAndSettle();
      final due = (await db.select(db.tasks).get()).single.dueDate!;
      final today = DateTime.now();
      expect(due, DateTime(today.year, today.month, today.day));
      expect(find.text(_en.tasksGroupToday), findsOneWidget);
      await unmount(tester);
    });

    testWidgets('a tick moves it to Done, which opens on a tap', (tester) async {
      await db.into(db.tasks).insert(_task('Water the plants'));
      await pump(tester);
      await tester.tap(find.byKey(const ValueKey('task-tick-Water the plants')));
      await tester.pumpAndSettle();
      expect(find.text('Water the plants'), findsNothing);
      await tester.tap(find.text('${_en.tasksGroupDone} · 1'));
      await tester.pumpAndSettle();
      expect(find.text('Water the plants'), findsOneWidget);
      await tester.tap(find.byTooltip(_en.taskMarkNotDone));
      await tester.pumpAndSettle();
      expect(find.text(_en.tasksGroupNoDate), findsOneWidget);
      await unmount(tester);
    });

    testWidgets('a failure to read them offers to try again', (tester) async {
      await pump(tester, error: StateError('disk'));
      expect(find.byType(AuraFailureView), findsOneWidget);
      expect(find.textContaining('disk'), findsNothing);
      expect(find.widgetWithText(AuraButton, 'Retry'), findsOneWidget);
    });

    testWidgets('Arabic: right to left, with nothing cut off', (tester) async {
      await pump(tester, locale: const Locale('ar'), tasks: [
        _task('كلّم البنك', due: DateTime.now().add(const Duration(days: 2))),
        _task('late', due: DateTime.now().subtract(const Duration(days: 3))),
      ]);
      expect(find.text(_ar.tasksGroupThisWeek), findsOneWidget);
      expect(find.text(_ar.tasksGroupOverdue), findsOneWidget);
      final tick = tester.getCenter(find.byKey(const ValueKey('task-tick-late')));
      expect(tick.dx, greaterThan(tester.getCenter(find.text('late')).dx));
      await tester.tap(find.text('late'));
      await tester.pumpAndSettle();
      expect(find.text(_ar.tasksEdit), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
