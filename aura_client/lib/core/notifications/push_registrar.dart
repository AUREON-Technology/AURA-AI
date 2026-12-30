// Registers this install for push and opens the right screen when an alert is tapped.
//
// The permission prompt is asked when the person starts their first Engineer session or turns alerts
// on themselves, never at launch (phone spec 6.7). An alert carries a kind and an id only; tapping
// opens the page it is about and nothing is approved from the notification.
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import '../../features/auth/presentation/auth_provider.dart';
import '../../features/chat/data/chat_repository.dart' show activeConversationIdProvider;
import '../../features/inbox/presentation/inbox_page.dart' show InboxPage;
import '../../features/notifications/notifications_client.dart';
import '../../features/tasks/presentation/tasks_page.dart' show TasksPage;
import '../config/app_links.dart' show desktopSignInPath;
import '../network/aura_api_error.dart';
import '../platform/aura_platform.dart';
import '../routing/router.dart';
import 'push_registration.dart';
import 'push_token_source.dart';

const _deviceIdKey = 'aura.push.device_id';

/// Whether alerts reach this phone, as the Notifications page says it.
enum AlertStatus {
  /// This build cannot receive alerts.
  unsupported,

  /// Refused in the phone's settings.
  denied,

  /// Never asked: the person can turn them on here.
  notAsked,

  /// Allowed on the phone, but the server could not be told.
  notRegistered,

  /// Allowed and registered; AURA is not sending alerts yet.
  waiting,
  on,
}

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

  /// Registers the current token with the gateway. Null when there is nothing to register (no
  /// permission, no token, a platform without push) or the gateway cannot be reached: a missed
  /// registration is retried the next time the app starts or someone signs in.
  Future<PushRegistration?> _register() async {
    if (!_source.supported) return null;
    try {
      final token = await _source.token();
      if (token == null || token.isEmpty) return null;
      final result = await _client.register(deviceId: await _deviceId(), token: token, platform: 'android');
      return result.registered ? result : null;
    } catch (e) {
      debugPrint('[push] registration skipped: $e');
      return null;
    }
  }

  Future<bool> register() async => await _register() != null;

  /// Called when a first session starts, and by "Turn on alerts": asks for permission if it was never
  /// asked, then registers. Returns what the person ended up with, so a page can say alerts are off
  /// in the phone's settings.
  Future<PushPermission> enable() async {
    var permission = await _source.permission();
    if (permission == PushPermission.notAsked) permission = await _source.request();
    if (permission == PushPermission.granted) await register();
    return permission;
  }

  /// Once signed in: refreshes the registration if the person already allowed alerts. Never prompts.
  Future<void> syncIfAllowed() async {
    if (await _source.permission() == PushPermission.granted) await register();
  }

  /// What is true right now. Registers again when alerts are allowed, which is how the server's side
  /// is known. Never prompts.
  Future<AlertStatus> status() async => switch (await _source.permission()) {
        PushPermission.unsupported => AlertStatus.unsupported,
        PushPermission.denied => AlertStatus.denied,
        PushPermission.notAsked => AlertStatus.notAsked,
        PushPermission.granted => switch (await _register()) {
            null => AlertStatus.notRegistered,
            PushRegistration(delivering: true) => AlertStatus.on,
            _ => AlertStatus.waiting,
          },
      };

  /// Asks AURA to send this phone one alert.
  Future<PushTestResult> sendTest() async {
    try {
      return await _client.sendTest(await _deviceId());
    } catch (e) {
      debugPrint('[push] test alert failed: $e');
      return PushTestResult.failed;
    }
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
      // An unattended run has no session page: what waits for the person is in Notifications.
      'approval_needed' when open.sessionKind == 'agent_run' => InboxPage.path,
      'session_finished' || 'session_failed' || 'chat_reply' || 'approval_needed' => _sessionRoute(open),
      'plan_ready' || 'task_finished' => open.taskId.isEmpty ? _listRoute : _taskRoute(open),
      // Nothing in the app edits an agent now; the alert itself says what paused and why.
      'agent_paused' => InboxPage.path,
      'task_reminder' => TasksPage.path,
      'test' => '/engineer-notifications',
      _ => null,
    };

/// The list of builds: Code's own, except in the desktop app, which has its page.
String get _listRoute => isDesktopIde ? '/engineer-tasks' : '/engineer-history';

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

/// How long a tapped alert waits for its person to sign in.
const pendingAlertLifetime = Duration(minutes: 15);

/// The page of an alert tapped before the app could open it: signed out, or still starting. Kept in
/// memory only.
class PendingAlertRoute extends Notifier<({String route, DateTime at})?> {
  @override
  ({String route, DateTime at})? build() => null;

  void hold(String route) => state = (route: route, at: DateTime.now());

  void clear() => state = null;

  /// The route if it is still worth opening, forgetting it either way.
  String? take() {
    final held = state;
    state = null;
    if (held == null || DateTime.now().difference(held.at) > pendingAlertLifetime) return null;
    return held.route;
  }
}

final pendingAlertRouteProvider =
    NotifierProvider<PendingAlertRoute, ({String route, DateTime at})?>(PendingAlertRoute.new);

/// The latest alert that arrived while the app was open and is not about the page on screen.
/// `ForegroundAlerts` shows it.
class ForegroundAlert extends Notifier<PushAlert?> {
  @override
  PushAlert? build() => null;

  void show(PushAlert alert) => state = alert;

  @override
  bool updateShouldNotify(PushAlert? previous, PushAlert? next) => true; // the same words twice are two alerts
}

final foregroundAlertProvider = NotifierProvider<ForegroundAlert, PushAlert?>(ForegroundAlert.new);

/// Pages a tapped alert must not be opened over: signing in, first-run setup, and an invite.
const _notReadyPages = {'', '/login', '/onboarding', '/invite', desktopSignInPath};

/// Listened to for the life of the signed-in app (from `signedInSessionProvider`): keeps the
/// registration fresh, opens screens from taps and passes on alerts that arrive while it is open.
final pushLifecycleProvider = Provider<void>((ref) {
  final source = ref.read(pushTokenSourceProvider);
  if (!source.supported) return;
  final registrar = ref.read(pushRegistrarProvider);
  final location = ref.read(pushLocationProvider);

  void openPending() {
    if (!ref.mounted || ref.read(pendingAlertRouteProvider) == null) return;
    if (ref.read(authProvider).value == null || _notReadyPages.contains(location.current())) return;
    final route = ref.read(pendingAlertRouteProvider.notifier).take();
    if (route != null) ref.read(pushNavigatorProvider)(route);
  }

  // Signing in as anyone registers this phone for them: signing out took it off, and the app may not
  // be restarted in between.
  ref.listen(authProvider.select((auth) => auth.value?.id), (previous, next) {
    if (next != null && next != previous) unawaited(registrar.syncIfAllowed());
    // An alert of the account that just signed out is not the next person's.
    if (next == null && previous != null) ref.read(pendingAlertRouteProvider.notifier).clear();
  }, fireImmediately: true);

  final refreshes = source.tokenRefreshes.listen((_) => unawaited(registrar.register()), onError: (_) {});
  final opens = source.opens.listen((open) {
    final route = routeForPush(open);
    if (route == null) return;
    ref.read(pendingAlertRouteProvider.notifier).hold(route);
    openPending();
  }, onError: (_) {});
  // After sign-in the router still has to reach the first page; the alert opens on top of that. Not
  // from inside the router's own notification: it is still settling then.
  void onMoved() => scheduleMicrotask(openPending);
  location.listenable?.addListener(onMoved);

  final arrivals = source.foreground.listen((alert) {
    if (ref.read(authProvider).value == null) return;
    if (_isOnScreen(ref, alert.open, location.current())) {
      // They are looking at it: no message, and nothing left unread for it.
      unawaited(_markSeen(ref, alert.open));
      return;
    }
    ref.invalidate(serverInboxProvider);
    ref.read(foregroundAlertProvider.notifier).show(alert);
  }, onError: (_) {});

  ref.onDispose(() {
    unawaited(refreshes.cancel());
    unawaited(opens.cancel());
    unawaited(arrivals.cancel());
    location.listenable?.removeListener(onMoved);
  });
});

/// Whether the page on screen already shows what the alert is about: its own page, or, for a held call,
/// the chat it was asked in.
bool _isOnScreen(Ref ref, PushOpen open, String location) {
  final route = routeForPush(open);
  if (route != null && Uri.decodeFull(route) == Uri.decodeFull(location)) return true;
  return location == '/chat' && open.sessionId.isNotEmpty && ref.read(activeConversationIdProvider) == open.sessionId;
}

/// Marks the inbox rows about the session on screen as read. Best effort: a row that stays unread is
/// cleared when the inbox is opened.
Future<void> _markSeen(Ref ref, PushOpen open) async {
  if (open.sessionId.isEmpty) return;
  try {
    final client = ref.read(notificationsClientProvider);
    final rows = (await client.list(limit: 20)).items;
    for (final row in rows) {
      if (!row.read && row.params['session_id'] == open.sessionId && row.kind == open.type) {
        await client.markRead(row.id);
      }
    }
  } on AuraApiError catch (e) {
    debugPrint('[push] could not mark the alert read: $e');
  }
  if (ref.mounted) ref.invalidate(serverInboxProvider);
}

/// How a tapped alert navigates: the app's router. Tests override it.
final pushNavigatorProvider = Provider<void Function(String route)>(
  (ref) => (route) => unawaited(ref.read(routerProvider).push(route)),
);

/// The page on screen, and what to listen to for it changing. Tests override it.
class PushLocation {
  const PushLocation({required this.current, this.listenable});

  final String Function() current;
  final Listenable? listenable;
}

final pushLocationProvider = Provider<PushLocation>((ref) {
  final delegate = ref.read(routerProvider).routerDelegate;
  return PushLocation(
    // Empty until the router has read its first address.
    current: () => delegate.currentConfiguration.lastOrNull?.matchedLocation ?? '',
    listenable: delegate,
  );
});
