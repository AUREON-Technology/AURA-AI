// Where this install's push token and permission come from. A small interface so everything above
// it is tested with a fake: the real source needs a device and a Firebase project.
import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

enum PushPermission {
  /// The person has not been asked yet.
  notAsked,
  granted,

  /// Refused in the phone's settings, or by the prompt. The app cannot ask again.
  denied,

  /// This build cannot receive push (web, desktop, or a platform not shipped yet).
  unsupported,
}

/// A tap on an alert: the type the server sent (`session_finished`, `approval_needed`, ...) and the
/// session it concerns. The alert carries ids only, never content.
class PushOpen {
  const PushOpen({
    required this.type,
    this.sessionId = '',
    this.taskId = '',
    this.linkId = '',
    this.sessionKind = '',
  });

  /// The alert's data as the server sent it (`aura_core/push/notifier.py`), or null when it names no
  /// type.
  static PushOpen? fromData(Map<String, dynamic> data) {
    String at(String key) => data[key]?.toString() ?? '';
    if (at('type').isEmpty) return null;
    return PushOpen(
      type: at('type'),
      sessionId: at('session_id'),
      taskId: at('task_id'),
      linkId: at('link_id'),
      sessionKind: at('session_kind'),
    );
  }

  final String type;
  final String sessionId;
  final String taskId;

  /// Set when the session belongs to a phone-linked IDE (Remote Control): `sessionId` is then that
  /// IDE's session id, not a local chat id.
  final String linkId;

  /// `ide`, `cloud` or `local` when the server says which family `sessionId` is in (`agent_run` for a
  /// paused unattended run); empty from an older server, where `linkId` is the only hint.
  final String sessionKind;
}

/// An alert that arrived while the app was open. The phone shows nothing by itself then, so the app
/// says it: the words are the server's own generic ones, in the person's language.
class PushAlert {
  const PushAlert({required this.open, required this.body});

  final PushOpen open;
  final String body;
}

abstract class PushTokenSource {
  /// Whether this build can receive push at all. Android first (the owner's iOS key is not set up).
  bool get supported;

  Future<PushPermission> permission();

  /// Shows the system prompt where one exists. Only called when a session is first started.
  Future<PushPermission> request();

  Future<String?> token();

  Stream<String> get tokenRefreshes;

  /// Taps on an alert, including the one that launched the app (delivered first).
  Stream<PushOpen> get opens;

  /// Alerts that arrive while the app is on screen.
  Stream<PushAlert> get foreground;
}

class FirebasePushTokenSource implements PushTokenSource {
  FirebasePushTokenSource({@visibleForTesting FirebaseMessaging? messaging}) : _messaging = messaging;

  FirebaseMessaging? _messaging;
  FirebaseMessaging get _fm => _messaging ??= FirebaseMessaging.instance;

  @override
  bool get supported => !kIsWeb && defaultTargetPlatform == TargetPlatform.android && Firebase.apps.isNotEmpty;

  PushPermission _map(AuthorizationStatus status) => switch (status) {
        AuthorizationStatus.authorized || AuthorizationStatus.provisional => PushPermission.granted,
        AuthorizationStatus.denied || AuthorizationStatus.deniedPermanently => PushPermission.denied,
        AuthorizationStatus.notDetermined => PushPermission.notAsked,
      };

  @override
  Future<PushPermission> permission() async {
    if (!supported) return PushPermission.unsupported;
    try {
      return _map((await _fm.getNotificationSettings()).authorizationStatus);
    } catch (e) {
      debugPrint('[push] permission unreadable: $e');
      return PushPermission.unsupported;
    }
  }

  @override
  Future<PushPermission> request() async {
    if (!supported) return PushPermission.unsupported;
    try {
      return _map((await _fm.requestPermission()).authorizationStatus);
    } catch (e) {
      debugPrint('[push] permission request failed: $e');
      return PushPermission.unsupported;
    }
  }

  @override
  Future<String?> token() async {
    if (!supported) return null;
    try {
      return await _fm.getToken();
    } catch (e) {
      debugPrint('[push] no token: $e');
      return null;
    }
  }

  @override
  Stream<String> get tokenRefreshes => supported ? _fm.onTokenRefresh : const Stream.empty();

  @override
  Stream<PushOpen> get opens async* {
    if (!supported) return;
    final first = await _fm.getInitialMessage();
    final open = first == null ? null : PushOpen.fromData(first.data);
    if (open != null) yield open;
    await for (final message in FirebaseMessaging.onMessageOpenedApp) {
      final next = PushOpen.fromData(message.data);
      if (next != null) yield next;
    }
  }

  @override
  Stream<PushAlert> get foreground async* {
    if (!supported) return;
    await for (final message in FirebaseMessaging.onMessage) {
      final open = PushOpen.fromData(message.data);
      final body = message.notification?.body ?? '';
      if (open != null && body.isNotEmpty) yield PushAlert(open: open, body: body);
    }
  }
}

final pushTokenSourceProvider = Provider<PushTokenSource>((ref) => FirebasePushTokenSource());
