import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;

import 'package:aura_client/core/network/aura_failure.dart' show localizedDate;

/// Which part of the Chats list a chat sits in, by the day of its newest message.
enum ChatsListDay { today, yesterday, earlier }

/// The clock the Chats list reads "now" from. Tests override it with a fixed time, so a row's
/// group does not depend on when the suite runs.
final chatsListClockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

/// The calendar day of [at] in the device's own time zone, as a local midnight.
DateTime _localDay(DateTime at) {
  final local = at.toLocal();
  return DateTime(local.year, local.month, local.day);
}

/// Today when [lastActivity] falls on the same local calendar day as [now] (or later: a clock a
/// little ahead of this device's), Yesterday when on the local day before, Earlier otherwise.
/// A chat with no known activity (no message on this device yet) is Earlier.
///
/// Days are compared by their local date, not by 24-hour spans: a message at 23:59 is Yesterday
/// one minute later, and the day before is found by date arithmetic, so a 23- or 25-hour day at a
/// daylight-saving change still has exactly one Yesterday.
ChatsListDay chatsListDayOf(DateTime? lastActivity, DateTime now) {
  if (lastActivity == null) return ChatsListDay.earlier;
  final day = _localDay(lastActivity);
  final today = _localDay(now);
  if (!day.isBefore(today)) return ChatsListDay.today;
  final yesterday = DateTime(today.year, today.month, today.day - 1);
  if (!day.isBefore(yesterday)) return ChatsListDay.yesterday;
  return ChatsListDay.earlier;
}

/// [ids] split into Today, Yesterday and Earlier by [activity], keeping their order inside each
/// group (the list arrives newest first). Groups with no chats are left out.
List<({ChatsListDay day, List<String> ids})> groupChatsByDay(
  List<String> ids,
  Map<String, DateTime> activity,
  DateTime now,
) {
  final byDay = {for (final d in ChatsListDay.values) d: <String>[]};
  for (final id in ids) {
    byDay[chatsListDayOf(activity[id], now)]!.add(id);
  }
  return [
    for (final d in ChatsListDay.values)
      if (byDay[d]!.isNotEmpty) (day: d, ids: byDay[d]!),
  ];
}

/// The time a row shows beside its title: the clock time today, the weekday within the last week,
/// the month and day this year, and the full date before that. [use24Hour] follows the device's
/// own setting; [locale] the language on screen.
String chatsListTimeLabel(DateTime at, DateTime now, String locale, {bool use24Hour = false}) {
  final local = at.toLocal();
  final today = _localDay(now);
  final day = _localDay(local);
  if (!day.isBefore(today)) {
    return localizedDate(use24Hour ? DateFormat.Hm : DateFormat.jm, locale, local);
  }
  final weekAgo = DateTime(today.year, today.month, today.day - 6);
  if (!day.isBefore(weekAgo)) return localizedDate(DateFormat.E, locale, local);
  if (day.year == today.year) return localizedDate(DateFormat.MMMd, locale, local);
  return localizedDate(DateFormat.yMMMd, locale, local);
}
