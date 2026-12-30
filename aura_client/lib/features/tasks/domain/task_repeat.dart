import 'package:aura_client/core/database/database.dart';

/// How often a task comes round again. [rule] is what is stored and what the server reads
/// (`aura_core/domain/reminders.py`); a rule this version does not know is [never].
enum TaskRepeat {
  never(null),
  daily('daily'),
  weekly('weekly'),
  monthly('monthly');

  const TaskRepeat(this.rule);

  final String? rule;

  static TaskRepeat of(String? rule) =>
      rule == null ? never : values.firstWhere((repeat) => repeat.rule == rule, orElse: () => never);
}

DateTime _nth(DateTime start, TaskRepeat repeat, int n) {
  DateTime on(int year, int month, int day) => DateTime(year, month, day, start.hour, start.minute, start.second);
  if (repeat != TaskRepeat.monthly) {
    return on(start.year, start.month, start.day + n * (repeat == TaskRepeat.weekly ? 7 : 1));
  }
  // A month too short for the day uses its last one.
  final lastDay = DateTime(start.year, start.month + n + 1, 0).day;
  return on(start.year, start.month + n, start.day < lastDay ? start.day : lastDay);
}

/// The first time later than [after] in the series that [start] begins ([start] itself counts), on the
/// clock on the wall: nine stays nine when the clocks change. Null when nothing repeats. The server
/// holds the same rule, checked against the same cases (`test/fixtures/task_repeat_cases.json`).
DateTime? nextOccurrence(DateTime start, TaskRepeat repeat, {required DateTime after}) {
  if (repeat == TaskRepeat.never) return null;
  final local = start.toLocal();
  if (local.isAfter(after)) return local;
  final days = after.difference(local).inDays;
  var n = switch (repeat) { TaskRepeat.weekly => days ~/ 7, TaskRepeat.monthly => days ~/ 31, _ => days } - 1;
  if (n < 0) n = 0;
  while (true) {
    final found = _nth(local, repeat, n);
    if (found.isAfter(after)) return found;
    n++;
  }
}

/// Whether an alert is still to come for [task]: not one that was sent, unless it repeats.
bool hasReminder(Task task, DateTime now) {
  final at = task.remindAt;
  return !task.isCompleted &&
      at != null &&
      (at.isAfter(now) || TaskRepeat.of(task.repeatRule) != TaskRepeat.never);
}
