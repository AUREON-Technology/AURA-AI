// The person's notification settings (`/api/v3/me/notification-settings`): which kinds are off, and
// quiet hours. The Engineer's Notifications page is the only screen that edits them.
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/platform/device_timezone.dart';

/// The server's name for each switch the Engineer page shows, and every notification kind each one
/// covers. A switch is on when all of its kinds are on, and flipping it sets all of them together.
class EngineerAlertKinds {
  const EngineerAlertKinds._();

  static const needsApproval = ['approval_pending', 'plan_ready'];
  static const sessionFinished = ['session_finished', 'task_finished'];
  static const failed = ['session_failed', 'run_failed'];
  static const replies = ['chat_reply'];
}

/// "HH:MM" to minutes after midnight, or null when it is not a time of day.
int? parseClock(Object? text) {
  if (text is! String) return null;
  final m = RegExp(r'^(\d{2}):(\d{2})$').firstMatch(text);
  if (m == null) return null;
  final h = int.parse(m.group(1)!);
  final min = int.parse(m.group(2)!);
  return h <= 23 && min <= 59 ? h * 60 + min : null;
}

String formatClock(int minute) =>
    '${(minute ~/ 60).toString().padLeft(2, '0')}:${(minute % 60).toString().padLeft(2, '0')}';

/// A daily window with no push. Minutes are after local midnight in [timezone]; it may cross
/// midnight. The server evaluates it, so a phone in another time zone cannot defeat it.
class QuietHours {
  const QuietHours({
    this.enabled = false,
    this.startMinute = 22 * 60,
    this.endMinute = 7 * 60,
    this.timezone = 'UTC',
  });

  final bool enabled;
  final int startMinute;
  final int endMinute;
  final String timezone;

  QuietHours copyWith({bool? enabled, int? startMinute, int? endMinute, String? timezone}) => QuietHours(
        enabled: enabled ?? this.enabled,
        startMinute: startMinute ?? this.startMinute,
        endMinute: endMinute ?? this.endMinute,
        timezone: timezone ?? this.timezone,
      );

  /// The server's wire shape (IDE backend contract, section 6): `start` and `end` as "HH:MM".
  factory QuietHours.fromJson(Object? raw) {
    if (raw is! Map) return const QuietHours();
    final zone = raw['timezone'];
    return QuietHours(
      enabled: raw['enabled'] == true,
      startMinute: parseClock(raw['start']) ?? 22 * 60,
      endMinute: parseClock(raw['end']) ?? 7 * 60,
      timezone: zone is String && zone.isNotEmpty ? zone : 'UTC',
    );
  }

  Map<String, dynamic> toJson() => {
        'enabled': enabled,
        'start': formatClock(startMinute),
        'end': formatClock(endMinute),
        'timezone': timezone,
      };

  @override
  bool operator ==(Object other) =>
      other is QuietHours &&
      other.enabled == enabled &&
      other.startMinute == startMinute &&
      other.endMinute == endMinute &&
      other.timezone == timezone;

  @override
  int get hashCode => Object.hash(enabled, startMinute, endMinute, timezone);
}

class NotificationSettings {
  const NotificationSettings({
    this.disabledKinds = const {},
    this.quietHours = const QuietHours(),
    this.pushEnabled = true,
  });

  /// Every kind the server reports as off, including the ones this page does not show (billing and
  /// others): saving sends them all back, so editing three switches never turns the rest on.
  final Set<String> disabledKinds;
  final QuietHours quietHours;

  /// Off stops every alert to the person's phones and keeps the inbox. A server that does not say has
  /// no such switch, and sends.
  final bool pushEnabled;

  bool isOn(List<String> kinds) => kinds.every((k) => !disabledKinds.contains(k));

  NotificationSettings withKinds(List<String> kinds, {required bool on}) => NotificationSettings(
        disabledKinds: on ? ({...disabledKinds}..removeAll(kinds)) : {...disabledKinds, ...kinds},
        quietHours: quietHours,
        pushEnabled: pushEnabled,
      );

  NotificationSettings withQuietHours(QuietHours quiet) =>
      NotificationSettings(disabledKinds: disabledKinds, quietHours: quiet, pushEnabled: pushEnabled);

  NotificationSettings withPush({required bool on}) =>
      NotificationSettings(disabledKinds: disabledKinds, quietHours: quietHours, pushEnabled: on);

  factory NotificationSettings.fromJson(Map<String, dynamic> json) {
    final kinds = json['kinds'];
    return NotificationSettings(
      disabledKinds: {
        if (kinds is Map)
          for (final e in kinds.entries)
            if (e.value == false) e.key.toString(),
      },
      quietHours: QuietHours.fromJson(json['quiet_hours']),
      pushEnabled: json['push_enabled'] != false,
    );
  }

  Map<String, dynamic> toJson() => {
        'disabled_kinds': disabledKinds.toList()..sort(),
        'quiet_hours': quietHours.toJson(),
        'push_enabled': pushEnabled,
      };
}

class NotificationSettingsRepository {
  NotificationSettingsRepository(this._api);

  final AuraApiClient _api;

  Future<NotificationSettings> load() async =>
      NotificationSettings.fromJson(await _api.json(method: 'GET', path: '/api/v3/me/notification-settings'));

  /// Replaces what the server holds with [settings] and returns what it stored. An older server
  /// ignores `quiet_hours`, so the answer shows what actually took effect.
  Future<NotificationSettings> save(NotificationSettings settings) async =>
      NotificationSettings.fromJson(await _api.json(
        method: 'PUT',
        path: '/api/v3/me/notification-settings',
        body: settings.toJson(),
      ));

  /// The device's IANA zone for a new quiet-hours window; 'UTC' only when the platform cannot say.
  Future<String> deviceZone() async => (await deviceTimezone()) ?? 'UTC';
}

final notificationSettingsRepositoryProvider = Provider<NotificationSettingsRepository>(
  (ref) => NotificationSettingsRepository(ref.read(auraApiClientProvider)),
);

final notificationSettingsProvider = FutureProvider.autoDispose<NotificationSettings>(
  (ref) => ref.read(notificationSettingsRepositoryProvider).load(),
  retry: (_, _) => null,
);
