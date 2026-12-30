/// Reminders and repeats on a task (simpler app, step 7, ADR-091): the rule, what a tick does to a
/// repeating task, the rows of the task sheet, and the line in Notifications.
library;

import 'dart:convert';
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/core/notifications/push_token_source.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/features/tasks/data/task_repository.dart';
import 'package:aura_client/features/tasks/domain/task_repeat.dart';
import 'package:aura_client/features/tasks/presentation/tasks_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

final _en = lookupAppLocalizations(const Locale('en'));

/// The phone's answer when the app asks to send alerts.
class _Registrar implements PushRegistrar {
  _Registrar(this.answer);

  final PushPermission answer;
  int asked = 0;

  @override
  Future<PushPermission> enable() async {
    asked++;
    return answer;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Task _task(String id, {DateTime? due, DateTime? remindAt, String? repeat, bool done = false}) => Task(
      id: id,
      title: id,
      priority: 'medium',
      category: 'personal',
      dueDate: due,
      remindAt: remindAt,
      repeatRule: repeat,
      isCompleted: done,
      createdAt: DateTime(2026, 12, 1),
      isSynced: true,
    );

/// [hour]:00 on the day [days] from today.
DateTime _in(int days, [int hour = 9, int minute = 0]) {
  final now = DateTime.now();
  return DateTime(now.year, now.month, now.day + days, hour, minute);
}

void main() {
  setUpAll(() async {
    await initializeDateFormatting();
    await EncryptionService.init();
  });

  group('when it comes round again', () {
    final cases = (jsonDecode(File('test/fixtures/task_repeat_cases.json').readAsStringSync()) as Map)['cases'] as List;
    for (final item in cases.cast<Map<String, dynamic>>()) {
      test('${item['repeat']} from ${item['start']} after ${item['after']}', () {
        final found = nextOccurrence(DateTime.parse(item['start'] as String), TaskRepeat.of(item['repeat'] as String?),
            after: DateTime.parse(item['after'] as String));
        expect(found, item['next'] == null ? isNull : DateTime.parse(item['next'] as String));
      });
    }

    test('a bell is for an alert still to come', () {
      final now = DateTime(2026, 12, 30, 15);
      final sent = DateTime(2026, 12, 30, 9), ahead = DateTime(2026, 12, 31, 9);
      expect(hasReminder(_task('t', remindAt: ahead), now), isTrue);
      expect(hasReminder(_task('t', remindAt: sent), now), isFalse);
      expect(hasReminder(_task('t', remindAt: sent, repeat: 'daily'), now), isTrue);
      expect(hasReminder(_task('t', remindAt: ahead, done: true), now), isFalse);
      expect(hasReminder(_task('t', due: ahead), now), isFalse);
    });
  });

  group('on the device', () {
    late AppDatabase db;
    late TaskRepository tasks;
    setUp(() {
      db = AppDatabase.forTesting(NativeDatabase.memory());
      tasks = TaskRepository(db);
    });
    tearDown(() => db.close());

    Future<Task> only() async => (await db.select(db.tasks).get()).single;

    test('a tick moves a repeating task and its reminder on, and queues it for the other devices', () async {
      await db.into(db.tasks).insert(
          _task('Water', due: _in(-3, 9), remindAt: _in(-3, 8, 30), repeat: 'daily'));
      final following = await tasks.toggleTaskComplete('Water', false);
      final task = await only();
      expect(task.isCompleted, isFalse);
      expect(task.dueDate, following);
      expect(following!.isAfter(DateTime.now()), isTrue);
      expect((following.hour, following.minute), (9, 0));
      expect((task.remindAt!.hour, task.remindAt!.minute), (8, 30));
      final queued = jsonDecode((await db.select(db.outboxEntries).get()).single.payloadJson!) as Map;
      expect(queued['repeat_rule'], 'daily');
      expect(DateTime.parse(queued['remind_at'] as String), task.remindAt!.toUtc());
      expect(queued['completed_at'], isNull);
    });

    test('ticked before its time, it comes back on the day after the one it was for', () async {
      await db.into(db.tasks).insert(_task('Water', due: _in(2), repeat: 'weekly'));
      expect(await tasks.toggleTaskComplete('Water', false), _in(9));
    });

    test('an ordinary task ends, and its tick comes off again', () async {
      await db.into(db.tasks).insert(_task('Rent', due: _in(2), remindAt: _in(2)));
      expect(await tasks.toggleTaskComplete('Rent', false), isNull);
      expect((await only()).isCompleted, isTrue);
      expect(await tasks.toggleTaskComplete('Rent', true), isNull);
      expect((await only()).isCompleted, isFalse);
    });

    group('the sheet', () {
      late _Registrar registrar;

      Future<void> pump(WidgetTester tester, {PushPermission answer = PushPermission.granted}) async {
        registrar = _Registrar(answer);
        tester.view.physicalSize = const Size(400, 1400);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.reset);
        await tester.pumpWidget(ProviderScope(
          overrides: [
            databaseProvider.overrideWithValue(db),
            pushRegistrarProvider.overrideWithValue(registrar),
          ],
          child: MaterialApp(
            theme: AuraThemeV2.light,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: const TasksPage(),
          ),
        ));
        await tester.pumpAndSettle();
      }

      Future<void> tap(WidgetTester tester, String key) async {
        await tester.tap(find.byKey(ValueKey(key)));
        await tester.pumpAndSettle();
      }

      bool switchedOn(WidgetTester tester) =>
          tester.widget<Switch>(find.byKey(const ValueKey('task-remind-switch'))).value;

      Future<void> unmount(WidgetTester tester) async {
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pump(const Duration(milliseconds: 1));
      }

      testWidgets('a reminder is one switch: it comes at the time the task is due, and the row shows a bell',
          (tester) async {
        await db.into(db.tasks).insert(_task('Bank', due: _in(2, 16)));
        await pump(tester);
        expect(find.byKey(const ValueKey('task-bell-Bank')), findsNothing);
        await tester.tap(find.text('Bank'));
        await tester.pumpAndSettle();
        expect(switchedOn(tester), isFalse);
        expect(find.text(_en.tasksRemindHelp), findsOneWidget);
        await tap(tester, 'task-remind');
        expect(switchedOn(tester), isTrue);
        await tap(tester, 'task-save');
        expect((await only()).remindAt, _in(2, 16));
        expect(registrar.asked, 1);
        expect(find.byKey(const ValueKey('task-bell-Bank')), findsOneWidget);
        expect(find.byKey(const ValueKey('tasks-alerts-off')), findsNothing);
        await unmount(tester);
      });

      testWidgets('with no day it asks for one and a time first, and stays off when put away', (tester) async {
        await db.into(db.tasks).insert(_task('Bank'));
        await pump(tester);
        await tester.tap(find.text('Bank'));
        await tester.pumpAndSettle();
        await tap(tester, 'task-remind');
        expect(find.byType(DatePickerDialog), findsOneWidget);
        await tester.tap(find.text('Cancel'));
        await tester.pumpAndSettle();
        expect(switchedOn(tester), isFalse);

        await tap(tester, 'task-remind');
        await tester.tap(find.text('OK'));
        await tester.pumpAndSettle();
        expect(find.byType(TimePickerDialog), findsOneWidget);
        await tester.tap(find.text('Cancel'));
        await tester.pumpAndSettle();
        expect(switchedOn(tester), isFalse);
        await unmount(tester);
      });

      testWidgets('taking the time away takes the reminder away', (tester) async {
        await db.into(db.tasks).insert(_task('Bank', due: _in(2, 16), remindAt: _in(2, 16)));
        await pump(tester);
        await tester.tap(find.text('Bank'));
        await tester.pumpAndSettle();
        expect(switchedOn(tester), isTrue);
        await tap(tester, 'task-time-clear');
        expect(switchedOn(tester), isFalse);
        await tap(tester, 'task-save');
        expect((await only()).remindAt, isNull);
        expect(registrar.asked, 0);
        await unmount(tester);
      });

      testWidgets('a time that has passed is said, and nothing is saved', (tester) async {
        final hourAgo = DateTime.now().subtract(const Duration(hours: 25));
        await db.into(db.tasks).insert(_task('Bank', due: hourAgo.copyWith(minute: 30)));
        await pump(tester);
        await tester.tap(find.text('Bank'));
        await tester.pumpAndSettle();
        await tap(tester, 'task-remind');
        await tap(tester, 'task-save');
        expect(find.text(_en.tasksRemindPassed), findsOneWidget);
        expect((await only()).remindAt, isNull);

        // Every day is fine: it alerts next time.
        await tap(tester, 'task-repeat');
        await tap(tester, 'task-repeat-daily');
        expect(find.text(_en.tasksRepeatDaily), findsOneWidget);
        await tap(tester, 'task-save');
        final task = await only();
        expect(task.repeatRule, 'daily');
        expect(task.remindAt!.isAfter(DateTime.now()), isTrue);
        await unmount(tester);
      });

      testWidgets('one asked for earlier than the task, in a chat, is said and stays that much earlier', (tester) async {
        await db.into(db.tasks).insert(_task('Dentist', due: _in(2, 16), remindAt: _in(2, 15)));
        await pump(tester);
        await tester.tap(find.text('Dentist'));
        await tester.pumpAndSettle();
        expect(find.textContaining('An alert on your phone at '), findsOneWidget);
        expect(find.text(_en.tasksRemindHelp), findsNothing);
        await tester.enterText(find.byKey(const ValueKey('task-title')), 'Dentist, 2nd floor');
        await tap(tester, 'task-save');
        expect((await only()).remindAt, _in(2, 15));
        await unmount(tester);
      });

      testWidgets('a phone that refuses alerts is told that none can arrive', (tester) async {
        await db.into(db.tasks).insert(_task('Bank', due: _in(2, 16)));
        await pump(tester, answer: PushPermission.denied);
        await tester.tap(find.text('Bank'));
        await tester.pumpAndSettle();
        await tap(tester, 'task-remind');
        await tap(tester, 'task-save');
        expect((await only()).remindAt, _in(2, 16), reason: 'another phone of theirs may take it');
        expect(find.text(_en.tasksSavedAlertsOff), findsOneWidget);
        await unmount(tester);
      });

      testWidgets('ticking a repeating task says when it comes back', (tester) async {
        await db.into(db.tasks).insert(_task('Water', due: _in(0, 0), repeat: 'daily'));
        await pump(tester);
        await tap(tester, 'task-tick-Water');
        expect(find.byKey(const ValueKey('tasks-comes-back')), findsOneWidget);
        expect((await only()).dueDate, _in(1, 0));
        expect(find.text('Water'), findsOneWidget);
        await unmount(tester);
      });
    });
  });

  group('in Notifications', () {
    ServerNotification row() => ServerNotification(
        id: 'n1', kind: 'task_reminder', params: const {'task_id': 't1'}, read: false, createdAt: DateTime(2026, 12, 29));

    test('it names the task from this device, and opens Tasks', () {
      setCurrentL10n(_en);
      final known = AppNotification.fromServerNotification(row(), tasks: const {'t1': 'water the plants'});
      expect((known.title, known.route, known.isError), ('Reminder: water the plants', TasksPage.path, false));
      expect(AppNotification.fromServerNotification(row()).title, 'Reminder');
    });
  });

  test('a copy keeps the reminder it was given', () {
    final task = _task('t', remindAt: _in(1)).copyWith(title: 'u', repeatRule: const Value('weekly'));
    expect((task.remindAt, task.repeatRule), (_in(1), 'weekly'));
  });
}
