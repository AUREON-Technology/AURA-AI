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
        }) async =>
            saved.add('task'),
        addEvent: ({required title, description, required startTime, required endTime}) async =>
            saved.add('event'),
        addTransaction: ({
          required type,
          required amount,
          required category,
          description,
          required date,
        }) async =>
            saved.add('transaction'),
        logWater: (date, value) async => saved.add('water'),
        logSleep: (date, value) async => saved.add('sleep'),
        logCalories: (date, value) async => saved.add('calories'),
        logExercise: (date, value) async => saved.add('exercise'),
        logWeight: (date, value) async => saved.add('weight'),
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
  });
}
