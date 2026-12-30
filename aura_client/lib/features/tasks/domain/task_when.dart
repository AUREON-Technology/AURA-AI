import 'package:intl/intl.dart';

import 'package:aura_client/core/database/database.dart';

/// Where a task stands in the Tasks list: what is late first, what has no date last, done apart.
enum TaskGroup { overdue, today, thisWeek, later, noDate, done }

DateTime _day(DateTime at) => DateTime(at.year, at.month, at.day);

/// Whether [due] names a time of day. A date alone is stored as that day's midnight.
bool dueHasTime(DateTime due) {
  final at = due.toLocal();
  return at.hour != 0 || at.minute != 0;
}

/// The whole days from [now]'s day to [due]'s, counted on the calendar so a clock change in
/// between does not shift it.
int daysUntil(DateTime due, DateTime now) {
  final to = due.toLocal(), from = now.toLocal();
  return DateTime.utc(to.year, to.month, to.day).difference(DateTime.utc(from.year, from.month, from.day)).inDays;
}

/// Late: past its time, or, with no time, past its day.
bool isOverdue(DateTime due, DateTime now) =>
    dueHasTime(due) ? due.isBefore(now) : _day(due.toLocal()).isBefore(_day(now.toLocal()));

TaskGroup taskGroupOf(Task task, DateTime now) {
  if (task.isCompleted) return TaskGroup.done;
  final due = task.dueDate;
  if (due == null) return TaskGroup.noDate;
  if (isOverdue(due, now)) return TaskGroup.overdue;
  return switch (daysUntil(due, now)) {
    0 => TaskGroup.today,
    < 7 => TaskGroup.thisWeek,
    _ => TaskGroup.later,
  };
}

/// "Thursday, 4:00 PM" within the coming week, "Jan 12, 2027" beyond it or in the past. Of today only
/// the time is said, or null when there is none, since the group already says Today.
String? dueLabel(DateTime due, DateTime now, {required String locale, bool inToday = false}) {
  final at = due.toLocal();
  final days = daysUntil(due, now);
  final time = dueHasTime(due) ? DateFormat.jm(locale).format(at) : null;
  if (inToday && days == 0) return time;
  final day = days >= 0 && days < 7 ? DateFormat.EEEE(locale).format(at) : DateFormat.yMMMd(locale).format(at);
  return time == null ? day : (locale.startsWith('ar') ? '$day، $time' : '$day, $time');
}
