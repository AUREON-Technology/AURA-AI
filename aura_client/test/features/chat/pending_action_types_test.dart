import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/pending_actions_executor.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// Events, money and health have no screen since Life Hub was hidden
/// (2026-11-17), so Copilot must not save them where the user can't see them.
/// Tasks keep their screen (owner decision F-8, 2026-12-10).
void main() {
  group('pendingActionHasScreen', () {
    test('only tasks and unknown types pass', () {
      expect(pendingActionHasScreen('add_task'), isTrue);
      expect(pendingActionHasScreen('add_event'), isFalse);
      expect(pendingActionHasScreen('add_expense'), isFalse);
      expect(pendingActionHasScreen('add_income'), isFalse);
      expect(pendingActionHasScreen('log_health'), isFalse);
      // Unknown types still reach the executor, which reports them as failed.
      expect(pendingActionHasScreen('not_a_tool'), isTrue);
      expect(pendingActionHasScreen(null), isTrue);
    });
  });

  group('PendingActions.setActions', () {
    test('drops actions whose screen is hidden and keeps the rest', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final notifier = container.read(pendingActionsProvider('c1').notifier);

      notifier.setActions([
        {'type': 'add_task', 'params': {'title': 'Buy milk'}},
        {'type': 'add_event', 'params': {'title': 'Standup'}},
        {'type': 'add_expense', 'params': {'amount': 12}},
        {'type': 'add_income', 'params': {'amount': 50}},
        {'type': 'log_health', 'params': {'metric': 'water', 'value': 500}},
      ]);

      final kept = container.read(pendingActionsProvider('c1'));
      expect(kept, hasLength(1));
      expect((kept.single as Map)['type'], 'add_task');
    });

    test('a turn with only hidden actions leaves nothing to confirm', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      container.read(pendingActionsProvider('c2').notifier).setActions([
        {'type': 'add_event', 'params': {'title': 'Standup'}},
      ]);
      expect(container.read(pendingActionsProvider('c2')), isEmpty);
    });
  });

  group('PendingActionsExecutor', () {
    test('refuses hidden types without saving anything', () async {
      final saved = <String>[];
      final executor = PendingActionsExecutor(
        addTask: ({
          required title,
          description,
          required priority,
          dueDate,
          required category,
          remindAt,
          repeatRule,
        }) async =>
            saved.add('task'),
      );

      final outcome = await executor.execute([
        {
          'type': 'add_task',
          'params': {'title': 'Buy milk', 'priority': 'high', 'category': 'personal'},
        },
        {
          'type': 'add_event',
          'params': {
            'title': 'Standup',
            'start_time': '2026-12-14T09:00:00',
            'end_time': '2026-12-14T09:15:00',
          },
        },
        {'type': 'add_expense', 'params': {'amount': 12, 'category': 'food'}},
        {'type': 'add_income', 'params': {'amount': 50, 'category': 'salary'}},
        {'type': 'log_health', 'params': {'metric': 'water', 'value': 500}},
      ]);

      expect(saved, ['task']);
      expect(outcome.succeeded, 1);
      expect(outcome.failedLabels, hasLength(4));
    });

    test('a task keeps the reminder and the repeat it was proposed with', () async {
      final saved = <(DateTime?, DateTime?, String?)>[];
      final executor = PendingActionsExecutor(
        addTask: ({
          required title,
          description,
          required priority,
          dueDate,
          required category,
          remindAt,
          repeatRule,
        }) async =>
            saved.add((dueDate, remindAt, repeatRule)),
      );
      final at = DateTime(DateTime.now().year + 5, 5, 1, 9);
      await executor.execute([
        {
          'type': 'add_task',
          'params': {'title': 'A', 'dueDate': at.toIso8601String(), 'remindAt': at.toIso8601String(), 'repeat': 'daily'},
        },
        // Approved after its time went by: the task is saved, and no alert is promised.
        {
          'type': 'add_task',
          'params': {'title': 'B', 'dueDate': '2020-05-01T09:00:00', 'remindAt': '2020-05-01T09:00:00'},
        },
        // A rule this version does not know, and one with no day to start from, are no repeat.
        {
          'type': 'add_task',
          'params': {'title': 'C', 'dueDate': at.toIso8601String(), 'repeat': 'hourly'},
        },
        {
          'type': 'add_task',
          'params': {'title': 'D', 'repeat': 'daily'},
        },
      ]);
      expect(saved, [
        (at, at, 'daily'),
        (DateTime(2020, 5, 1, 9), null, null),
        (at, null, null),
        (null, null, null),
      ]);
    });

    test('a repeating reminder approved late alerts at its next time', () {
      final at = reminderOf({'remindAt': '2020-05-01T09:00:00', 'repeat': 'daily'})!;
      expect(at.isAfter(DateTime.now()), isTrue);
      expect(at.difference(DateTime.now()), lessThan(const Duration(hours: 25)));
      expect((at.hour, at.minute), (9, 0));
    });
  });
}
