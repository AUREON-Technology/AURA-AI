// Registers this install for push and opens the right screen when an alert is tapped.
//
// The permission prompt is asked when the person starts their first Engineer session, never at
// launch (phone spec 6.7). An alert carries a kind and an id only; tapping opens the session and
// nothing is approved from the notification.
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import '../routing/router.dart';
import 'push_registration.dart';
import 'push_token_source.dart';

const _deviceIdKey = 'aura.push.device_id';

class PushRegistrar {
  PushRegistrar(this._source, this._client);

  final PushTokenSource _source;
  final PushRegistrationClient _client;

  Future<String> _deviceId() async {
    final prefs = await SharedPreferences.getInstance();
    final stored = prefs.getString(_deviceIdKey);
    if (stored != null && stored.isNotEmpty) return stored;
    final fresh = const Uuid().v4();
    await prefs.setString(_deviceIdKey, fresh);
    return fresh;
  }

  /// Registers the current token with the gateway. Quietly false when there is nothing to register
  /// (no permission, no token, a platform without push) or the gateway cannot be reached: a missed
  /// registration is retried the next time the app starts.
  Future<bool> register() async {
    if (!_source.supported) return false;
    try {
      final token = await _source.token();
      if (token == null || token.isEmpty) return false;
      final result = await _client.register(deviceId: await _deviceId(), token: token, platform: 'android');
      return result.registered;
    } catch (e) {
      debugPrint('[push] registration skipped: $e');
      return false;
    }
  }

  /// Called when a first session starts: asks for permission if it was never asked, then registers.
  /// Returns what the person ended up with, so a page can say alerts are off in the phone's settings.
  Future<PushPermission> enable() async {
    var permission = await _source.permission();
    if (permission == PushPermission.notAsked) permission = await _source.request();
    if (permission == PushPermission.granted) await register();
    return permission;
  }

  /// At app start, once signed in: refreshes the registration if the person already allowed alerts.
  /// Never prompts.
  Future<void> syncIfAllowed() async {
    if (await _source.permission() == PushPermission.granted) await register();
  }

  /// Sign-out: stop alerts for this install. Best effort and bounded, so signing out never waits.
  Future<void> unregister() async {
    if (!_source.supported) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      final id = prefs.getString(_deviceIdKey);
      if (id == null || id.isEmpty) return;
      await _client.unregister(id).timeout(const Duration(seconds: 5));
    } catch (e) {
      debugPrint('[push] unregister skipped: $e');
    }
  }
}

final pushRegistrarProvider = Provider<PushRegistrar>(
  (ref) => PushRegistrar(ref.read(pushTokenSourceProvider), ref.read(pushRegistrationClientProvider)),
);

/// Where a tap on an alert goes, or null for one this app has no screen for.
///
/// A session id means different things by family: a phone-linked IDE session's id belongs to the
/// joined session page, a cloud session's to its own page, a local chat's to the chat. An unknown
/// family is treated as a local chat (the only one a bare id has ever meant); no id opens Engineer
/// home.
String? routeForPush(PushOpen open) => switch (open.type) {
      // A held task names itself: the tap opens the task that needs the answer, not the chat
      // session it ran in. A held chat turn carries no task id and still opens its session.
      'approval_needed' when open.taskId.isNotEmpty => _taskRoute(open),
      'session_finished' || 'session_failed' || 'chat_reply' || 'approval_needed' => _sessionRoute(open),
      'plan_ready' || 'task_finished' => open.taskId.isEmpty ? '/engineer-tasks' : _taskRoute(open),
      _ => null,
    };

String _taskRoute(PushOpen open) => '/engineer-tasks/${Uri.encodeComponent(open.taskId)}';

String _sessionRoute(PushOpen open) {
  if (open.sessionId.isEmpty) return '/engineer-history';
  final id = Uri.encodeComponent(open.sessionId);
  if (open.sessionKind == 'ide' || (open.sessionKind.isEmpty && open.linkId.isNotEmpty)) {
    return '/engineer-remote-session/$id';
  }
  if (open.sessionKind == 'cloud') return '/engineer-cloud-session/$id';
  return '/engineer-session/$id';
}

/// Listened to for the life of the signed-in app (from `signedInSessionProvider`): keeps the
/// registration fresh and opens screens from taps.
final pushLifecycleProvider = Provider<void>((ref) {
  final source = ref.read(pushTokenSourceProvider);
  if (!source.supported) return;
  final registrar = ref.read(pushRegistrarProvider);
  unawaited(registrar.syncIfAllowed());
  final refreshes = source.tokenRefreshes.listen((_) => unawaited(registrar.register()), onError: (_) {});
  final opens = source.opens.listen((open) {
    final route = routeForPush(open);
    if (route != null) ref.read(pushNavigatorProvider)(route);
  }, onError: (_) {});
  ref.onDispose(() {
    unawaited(refreshes.cancel());
    unawaited(opens.cancel());
  });
});

/// How a tapped alert navigates: the app's router. Tests override it.
final pushNavigatorProvider = Provider<void Function(String route)>(
  (ref) => (route) => unawaited(ref.read(routerProvider).push(route)),
);
