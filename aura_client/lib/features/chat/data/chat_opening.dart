/// Which chat an app start opens on (docs/plans/new-chat-on-open_plan.md): a new, empty one,
/// except where the start is not really an opening -- a refreshed web page, or the desktop app
/// coming back from "Restart to update".
///
/// A new chat is only an id until its first message is stored, so openings leave nothing in the
/// Chats list. The desktop app does publish its open chat to a linked phone, so it takes the last
/// new chat again while that one is unused, instead of listing one more empty session per start.
library;

import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/platform/open_chat_memory.dart';

final _random = Random();

/// A new chat's id. The random digits keep two browser tabs restored in the same millisecond apart.
String newConversationId() {
  final suffix = _random.nextInt(1000).toString().padLeft(3, '0');
  return 'session_${DateTime.now().millisecondsSinceEpoch}$suffix';
}

/// A chat this start opens. [isNew] is a new chat of an earlier start that was never used: it is
/// opened as any new chat is.
typedef StartChat = ({String id, bool isNew});

/// The chat this start opens in place of a new one, handed out once: whatever asks again later (a
/// sign-out, another account) gets a new chat.
class ChatToReopen {
  ChatToReopen(this._chat);

  StartChat? _chat;

  StartChat? take() {
    final chat = _chat;
    _chat = null;
    return chat;
  }
}

ChatToReopen _fromTab() {
  final id = chatOfReloadedPage();
  return ChatToReopen(id == null ? null : (id: id, isNew: false));
}

/// The web answers this itself, from the tab. `main` overrides it on the desktop app, whose answer
/// has to be read from the device first ([DesktopChatOpening.load]).
final chatToReopenProvider = Provider<ChatToReopen>((ref) => _fromTab());

/// What the desktop app keeps between two starts. Every write is best effort: when one is lost, the
/// next start simply opens a new chat.
class DesktopChatOpening {
  const DesktopChatOpening();

  static const _unusedKey = 'chat.unused_new_chat';
  static const _restartKey = 'chat.reopen_after_restart';

  /// The chat the next start opens: the one that was open when the app restarted to update (once),
  /// else the last new chat when nothing was ever sent in it. Null starts a new one.
  Future<StartChat?> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final restart = prefs.getString(_restartKey);
      if (restart != null) {
        await prefs.remove(_restartKey);
        if (restart.isNotEmpty) return (id: restart, isNew: false);
      }
      final unused = prefs.getString(_unusedKey);
      if (unused == null || unused.isEmpty) return null;
      // It opens as a new chat, so nothing chosen for it last time comes along.
      await const ChatPlanChoiceStore().clear(unused);
      await const ChatPermissionModeStore().clear(unused);
      await const ChatModelChoiceStore().clear(unused);
      await const ChatSourcesChoiceStore().clear(unused);
      return (id: unused, isNew: true);
    } catch (e) {
      debugPrint('[Chat] could not read the chat to reopen: $e');
      return null;
    }
  }

  Future<void> _write(String what, Future<void> Function(SharedPreferences prefs) write) async {
    try {
      await write(await SharedPreferences.getInstance());
    } catch (e) {
      debugPrint('[Chat] $what failed: $e');
    }
  }

  /// [id] is a new chat with nothing sent in it yet.
  Future<void> rememberUnused(String id) =>
      _write('remembering the new chat', (prefs) => prefs.setString(_unusedKey, id));

  /// Something is being sent in [id], so it is a chat of its own from now on.
  Future<void> markUsed(String id) => _write('marking the chat used', (prefs) async {
        if (prefs.getString(_unusedKey) == id) await prefs.remove(_unusedKey);
      });

  /// The app is about to restart to update: the next start returns to [id].
  Future<void> reopenAfterRestart(String id) =>
      _write('keeping the open chat', (prefs) => prefs.setString(_restartKey, id));

  /// The restart did not happen.
  Future<void> cancelReopen() => _write('forgetting the restart', (prefs) => prefs.remove(_restartKey));
}

final desktopChatOpeningProvider = Provider<DesktopChatOpening>((ref) => const DesktopChatOpening());

/// What every new chat starts with: the model the person chose to "Use for new chats too", written
/// before its first message can be sent (the store waits for it). On the desktop app [id] is also
/// remembered as unused.
void startNewChat(Ref ref, String id) {
  unawaited(ref.read(chatModelChoiceStoreProvider).start(id).catchError((Object e) {
    debugPrint('[Chat] could not read the model for new chats: $e');
  }));
  if (isDesktopIde) unawaited(ref.read(desktopChatOpeningProvider).rememberUnused(id));
}

/// Tells the desktop app that a message is being sent in [id].
void noteChatUsed(Ref ref, String id) {
  if (isDesktopIde) unawaited(ref.read(desktopChatOpeningProvider).markUsed(id));
}
