import 'package:drift/drift.dart' show Value;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';

import '../data/task_repository.dart';
import '../domain/task_repeat.dart';
import '../domain/task_when.dart';

/// The person's tasks in the order the page shows them: a group per stretch of time, the groups with
/// nothing in them left out.
Map<TaskGroup, List<Task>> groupTasks(List<Task> tasks, DateTime now) {
  final groups = {for (final group in TaskGroup.values) group: <Task>[]};
  for (final task in tasks) {
    groups[taskGroupOf(task, now)]!.add(task);
  }
  int byDue(Task a, Task b) => a.dueDate!.compareTo(b.dueDate!);
  int byNewest(Task a, Task b) => b.createdAt.compareTo(a.createdAt);
  for (final MapEntry(key: group, value: list) in groups.entries) {
    list.sort(switch (group) {
      TaskGroup.noDate => byNewest,
      TaskGroup.done => (a, b) => (b.updatedAt ?? b.createdAt).compareTo(a.updatedAt ?? a.createdAt),
      _ => byDue,
    });
  }
  return groups..removeWhere((_, list) => list.isEmpty);
}

/// What the Tasks page does to a task.
class TasksViewModel extends Notifier<void> {
  @override
  void build() {}

  TaskRepository get _tasks => ref.read(taskRepositoryProvider);

  /// The day a repeating task comes back on once it is ticked; null for any other tick.
  Future<DateTime?> toggleComplete(Task task) => _tasks.toggleTaskComplete(task.id, task.isCompleted);

  Future<void> deleteTask(String id) => _tasks.deleteTask(id);

  /// Saves a new task, or the changes to [task]. The category and priority a task was given stay with
  /// it; the page shows neither.
  Future<void> save({
    Task? task,
    required String title,
    required String note,
    DateTime? due,
    DateTime? remindAt,
    TaskRepeat repeat = TaskRepeat.never,
  }) {
    final description = note.trim().isEmpty ? null : note.trim();
    if (task == null) {
      return _tasks.addTask(
        title: title.trim(),
        description: description,
        priority: 'medium',
        category: 'personal',
        dueDate: due,
        remindAt: remindAt,
        repeatRule: repeat.rule,
      );
    }
    return _tasks.updateTask(task.copyWith(
      title: title.trim(),
      description: Value(description),
      dueDate: Value(due),
      remindAt: Value(remindAt),
      repeatRule: Value(repeat.rule),
    ));
  }
}

final tasksViewModelProvider = NotifierProvider<TasksViewModel, void>(TasksViewModel.new);
