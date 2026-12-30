import 'package:flutter/foundation.dart';

import 'package:aura_client/features/tasks/domain/task_repeat.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/pending_action_types.dart';

export '../data/pending_action_types.dart';

String pendingActionLabel(dynamic type, dynamic params) {
  final t = type?.toString() ?? '';
  final p = params is Map ? params : const {};
  final l10n = currentL10n;
  if (t == 'add_task') return l10n.chatActionCreateTask('${p['title']}');
  return l10n.chatActionUnknownNamed(t);
}

DateTime? _time(dynamic value) => value == null ? null : DateTime.tryParse(value.toString())?.toLocal();

/// When a proposed task will alert the person, or null when it will not: it asked for no reminder, or
/// the time went by before it was approved. A repeating one alerts at its next time instead.
DateTime? reminderOf(Map<dynamic, dynamic> params) {
  final at = _time(params['remindAt']);
  final now = DateTime.now();
  if (at == null || at.isAfter(now)) return at;
  return nextOccurrence(at, TaskRepeat.of(params['repeat']?.toString()), after: now);
}

class PendingActionsOutcome {
  final int succeeded;
  final List<String> failedLabels;

  const PendingActionsOutcome({
    required this.succeeded,
    required this.failedLabels,
  });

  bool get allSucceeded => failedLabels.isEmpty;
  bool get allFailed => succeeded == 0 && failedLabels.isNotEmpty;
}

typedef AddTaskFn = Future<void> Function({
  required String title,
  String? description,
  required String priority,
  DateTime? dueDate,
  required String category,
  DateTime? remindAt,
  String? repeatRule,
});

class PendingActionsExecutor {
  final AddTaskFn addTask;

  const PendingActionsExecutor({required this.addTask});

  Future<PendingActionsOutcome> execute(List<dynamic> actions) async {
    final failed = <String>[];
    var succeeded = 0;

    for (final act in actions) {
      if (act is! Map) {
        failed.add(currentL10n.chatActionUnknown);
        continue;
      }
      final type = act['type'] ?? '';
      final params = act['params'] ?? {};
      final label = pendingActionLabel(type, params);

      try {
        await _executeOne(type.toString(), params is Map ? params : const {});
        succeeded++;
      } catch (e) {
        debugPrint('Action execution failed: $e');
        failed.add(label);
      }
    }

    return PendingActionsOutcome(succeeded: succeeded, failedLabels: failed);
  }

  Future<void> _executeOne(String type, Map<dynamic, dynamic> params) async {
    // A server or a saved conversation from before the change can still carry one: refused here,
    // so nothing is written to a screen the app no longer shows.
    if (!pendingActionHasScreen(type)) {
      throw StateError('No screen shows actions of type: $type');
    }
    switch (type) {
      case 'add_task':
        final due = _time(params['dueDate']);
        final repeat = due == null ? TaskRepeat.never : TaskRepeat.of(params['repeat']?.toString());
        await addTask(
          title: params['title'] ?? 'Task',
          description: params['description']?.toString(),
          priority: params['priority'] ?? 'medium',
          category: params['category'] ?? 'personal',
          dueDate: due,
          remindAt: reminderOf(params),
          repeatRule: repeat.rule,
        );
        return;
      default:
        throw StateError('Unknown action type: $type');
    }
  }
}
