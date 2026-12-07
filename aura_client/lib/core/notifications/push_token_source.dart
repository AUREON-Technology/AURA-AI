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

  final String type;
  final String sessionId;
  final String taskId;

  /// Set when the session belongs to a phone-linked IDE (Remote Control): `sessionId` is then that
  /// IDE's session id, not a local chat id.
  final String linkId;

  /// `ide`, `cloud` or `local` when the server says which family `sessionId` is in; empty from an
  /// older server, where `linkId` is the only hint.
  final String sessionKind;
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
    final open = first == null ? null : _open(first);
    if (open != null) yield open;
    await for (final message in FirebaseMessaging.onMessageOpenedApp) {
      final next = _open(message);
      if (next != null) yield next;
    }
  }

  static PushOpen? _open(RemoteMessage message) {
    final type = message.data['type']?.toString() ?? '';
    return type.isEmpty
        ? null
        : PushOpen(
            type: type,
            sessionId: message.data['session_id']?.toString() ?? '',
            taskId: message.data['task_id']?.toString() ?? '',
            linkId: message.data['link_id']?.toString() ?? '',
            sessionKind: message.data['session_kind']?.toString() ?? '',
          );
  }
}

final pushTokenSourceProvider = Provider<PushTokenSource>((ref) => FirebasePushTokenSource());
