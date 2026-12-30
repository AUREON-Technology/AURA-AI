import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/pending_actions_executor.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('ChatUiState', () {
    test('composer is locked while send is in flight or a stream is active', () {
      const idle = ChatUiState();
      expect(idle.composerLocked('a', isStreaming: false), isFalse);
      expect(idle.canSend('hello', conversationId: 'a', isStreaming: false), isTrue);

      expect(idle.canSend('  ', conversationId: 'a', isStreaming: false), isFalse);
      expect(idle.canSend('hello', conversationId: 'a', isStreaming: true), isFalse);

      const sending = ChatUiState(sendingIn: {'a'});
      expect(sending.composerLocked('a', isStreaming: false), isTrue);
      expect(sending.canSend('hello', conversationId: 'a', isStreaming: false), isFalse);
      // A send in one conversation leaves the others free.
      expect(sending.composerLocked('b', isStreaming: false), isFalse);
      expect(sending.canSend('hello', conversationId: 'b', isStreaming: false), isTrue);
    });
  });

  group('pendingActionLabel', () {
    test('formats known action types', () {
      expect(pendingActionLabel('add_task', {'title': 'Milk'}), 'Create Task: Milk');
      expect(pendingActionLabel('unknown', {}), 'Unknown Action: unknown');
    });
  });

  group('PendingActionsExecutor', () {
    test('executes add_task and reports unknown types as failures', () async {
      String? createdTitle;
      final executor = PendingActionsExecutor(
        addTask: ({
          required title,
          description,
          required priority,
          dueDate,
          required category,
          remindAt,
          repeatRule,
        }) async {
          createdTitle = title;
        },
      );

      final outcome = await executor.execute([
        {
          'type': 'add_task',
          'params': {'title': 'Buy milk', 'priority': 'high', 'category': 'personal'},
        },
        {'type': 'not_a_tool', 'params': {}},
      ]);

      expect(createdTitle, 'Buy milk');
      expect(outcome.succeeded, 1);
      expect(outcome.failedLabels, ['Unknown Action: not_a_tool']);
      expect(outcome.allSucceeded, isFalse);
      expect(outcome.allFailed, isFalse);
    });
  });
}
