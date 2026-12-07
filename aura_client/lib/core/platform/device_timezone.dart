import 'package:flutter/foundation.dart';
import 'package:flutter_timezone/flutter_timezone.dart';

/// The header the backend reads the device's IANA zone from (`services/user_time.py`). It
/// stores it on the user, so the scheduled insights and daily briefing compute "today" in the
/// user's own day rather than UTC's (audit F-17).
const clientTimezoneHeader = 'X-Client-Timezone';

/// Looks up the device's IANA zone name, or null when the platform cannot say.
typedef DeviceTimezoneLookup = Future<String?> Function();

/// The device's IANA zone ("Asia/Riyadh"), or null. Null is safe to send as "no header": the
/// backend then keeps whatever zone it already has, or UTC.
Future<String?> deviceTimezone() async {
  try {
    final zone = (await FlutterTimezone.getLocalTimezone()).identifier.trim();
    return zone.isEmpty ? null : zone;
  } catch (e) {
    // MissingPluginException in tests and on any platform without the plugin registered.
    debugPrint('[deviceTimezone] unavailable: $e');
    return null;
  }
}

/// The zone every API request reports in [clientTimezoneHeader].
///
/// Not only the insights call: the assistant's calendar, task and finance tools read a time
/// written without an offset in this zone and show instants back in it (audit AG-002), so a chat
/// turn needs it too. [deviceTimezone] is a platform-channel round trip, which is too much to
/// pay on every request for a value that changes when the user travels, so it is kept for
/// [ttl] -- the same lifetime as the attestation these headers ride with.
class ClientTimezone {
  ClientTimezone._();

  static const Duration ttl = Duration(minutes: 5);

  /// Replaced in tests; the real lookup everywhere else.
  static DeviceTimezoneLookup lookup = deviceTimezone;

  static String? _value;
  static DateTime? _at;

  static void clearCache() {
    _value = null;
    _at = null;
  }

  /// The device's IANA zone, or null when it cannot be read -- never throws, so a broken plugin
  /// cannot fail a request. An unreadable zone is cached too: retrying a missing plugin on every
  /// request would only repeat the failure.
  static Future<String?> current() async {
    final at = _at;
    if (at != null && DateTime.now().difference(at) < ttl) return _value;
    String? zone;
    try {
      zone = (await lookup())?.trim();
    } catch (e) {
      debugPrint('[ClientTimezone] lookup failed: $e');
    }
    _value = (zone == null || zone.isEmpty) ? null : zone;
    _at = DateTime.now();
    return _value;
  }
}
