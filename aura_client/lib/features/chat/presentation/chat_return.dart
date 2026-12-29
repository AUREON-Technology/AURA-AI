/// Coming back to the phone app after a while is an opening too (docs/plans/new-chat-on-open_plan.md):
/// Android and iOS keep the app running behind other apps, so its icon usually brings the same
/// screen back rather than starting it.
///
/// After [kNewChatAfterAway] away the open chat becomes a new one, unless something in it is
/// unfinished ([ChatReturn.newChatIfDue]). A shorter trip, such as copying something from another
/// app or picking a photo, never changes it. Phones only: a browser tab or a desktop window left
/// open was never closed.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';

import '../../voice_live/presentation/live_voice_view_model.dart';
import '../data/chat_repository.dart';
import '../data/chat_session_status.dart';
import '../data/turn_meta.dart';
import 'chat_view_model.dart';

/// How long the app has to be out of sight before coming back counts as opening it.
const kNewChatAfterAway = Duration(minutes: 5);

/// Whether the message box on screen holds text. The box's controller belongs to the chat page, so
/// the page says how to ask while it is mounted; with no page there is no unsent text to lose.
class ChatDraftProbe {
  bool Function()? _hasText;

  bool get hasText => _hasText?.call() ?? false;

  void attach(bool Function() hasText) => _hasText = hasText;

  /// Does nothing once another page has attached its own.
  void detach(bool Function() hasText) {
    if (_hasText == hasText) _hasText = null;
  }
}

final chatDraftProbeProvider = Provider<ChatDraftProbe>((ref) => ChatDraftProbe());

/// The clock [ChatReturn] measures the time away with. Tests override it.
final chatReturnClockProvider = Provider<DateTime Function()>((ref) => DateTime.now);

class ChatReturn {
  ChatReturn(this._ref);

  final Ref _ref;
  DateTime? _leftAt;
  bool _busyWhenLeft = false;

  bool _replying(String id) =>
      _ref.read(streamingMessagesProvider).containsKey(id) ||
      _ref.read(chatViewModelProvider).sendingIn.contains(id);

  /// The app went out of sight. A reply being written now, or a live voice call (which ends as the
  /// app is hidden), belongs to what the person comes back to, even when it has ended by then.
  void left() {
    _leftAt = _ref.read(chatReturnClockProvider)();
    final voice = _ref.exists(liveVoiceViewModelProvider) ? _ref.read(liveVoiceViewModelProvider).phase : 'idle';
    _busyWhenLeft = _replying(_ref.read(activeConversationIdProvider)) || (voice != 'idle' && voice != 'error');
  }

  bool _unfinished(String id) =>
      _busyWhenLeft ||
      _replying(id) ||
      _ref.read(chatDraftProbeProvider).hasText ||
      _ref.read(pendingChatImagesProvider(id)).isNotEmpty ||
      _ref.read(pendingActionsProvider(id)).isNotEmpty;

  /// Whether anything in any chat, or in the open one, would be lost if the app closed now: a reply
  /// being written, a live voice call, a file being read, unsent text or pictures, or an action waiting
  /// for the person.
  bool get unfinished {
    final id = _ref.read(activeConversationIdProvider);
    final voice = _ref.exists(liveVoiceViewModelProvider) ? _ref.read(liveVoiceViewModelProvider).phase : 'idle';
    return _ref.read(streamingMessagesProvider).isNotEmpty ||
        _ref.read(chatViewModelProvider).sendingIn.isNotEmpty ||
        (voice != 'idle' && voice != 'error') ||
        (_ref.exists(chatFilesProvider(id)) && (_ref.read(chatFilesProvider(id)).value?.uploading.isNotEmpty ?? false)) ||
        _ref.read(chatDraftProbeProvider).hasText ||
        _ref.read(pendingChatImagesProvider(id)).isNotEmpty ||
        _ref.read(pendingActionsProvider(id)).isNotEmpty;
  }

  /// The app is back in sight. Starts a new chat when it was away long enough, unless the open
  /// chat is still empty or something in it is unfinished: unsent text or pictures, a reply that
  /// was being written, suggested actions, or a call waiting for approval. Returns whether it did.
  Future<bool> newChatIfDue() async {
    final leftAt = _leftAt;
    _leftAt = null;
    if (leftAt == null) return false;
    if (_ref.read(chatReturnClockProvider)().difference(leftAt) < kNewChatAfterAway) return false;
    final id = _ref.read(activeConversationIdProvider);
    if (_unfinished(id)) return false;
    try {
      final chats = _ref.read(chatRepositoryProvider);
      if ((await chats.watchMessages(id, limit: 1).first).isEmpty) return false;
      final reply = (await chats.watchLatestAssistantMessages().first)[id];
      if (reply != null && heldOnThisDevice(reply, TurnMeta.decode(reply.turnMetaJson), DateTime.now())) return false;
    } catch (e) {
      debugPrint('[Chat] could not check the open chat, so it stays: $e');
      return false;
    }
    // The reads took a moment: a tapped notification or a first keystroke since then wins.
    if (!_ref.mounted || _ref.read(activeConversationIdProvider) != id || _unfinished(id)) return false;
    _ref.read(chatViewModelProvider.notifier).startNewSession();
    return true;
  }
}

final chatReturnProvider = Provider<ChatReturn>(ChatReturn.new);

/// Listened to for the life of the signed-in app (`signedInSessionProvider`).
final chatReturnDriverProvider = Provider<void>((ref) {
  if (kIsWeb) return;
  if (defaultTargetPlatform != TargetPlatform.android && defaultTargetPlatform != TargetPlatform.iOS) return;
  final chatReturn = ref.read(chatReturnProvider);
  // Hidden, not inactive: a permission dialog or the notification shade over the app is not leaving.
  final listener = AppLifecycleListener(
    onHide: chatReturn.left,
    onShow: () => unawaited(chatReturn.newChatIfDue()),
  );
  ref.onDispose(listener.dispose);
});
