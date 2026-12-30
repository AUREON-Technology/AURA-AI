/// Opening a chat from a list, a notification or the menu.
///
/// A Code session this device runs is a chat like any other in the local database, so the Chats list
/// and the menu's recents hold it too. Opened on the chat page it lost its coding assistant and its
/// folder: the page sends every message to the automatic assistant. It opens on its own Code page.
library;

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/core/platform/aura_platform.dart';

import '../data/chat_repository.dart';

/// The chats on this device that are Code sessions. A chat whose messages the server handed to the
/// coding assistant by itself is not one: those are asked of the automatic assistant.
final codeConversationIdsProvider = Provider.autoDispose<Set<String>>(
  (ref) => (ref.watch(agentConversationsStreamProvider(kEngineerAgentId)).value ?? const <String>[]).toSet(),
);

/// The Code page of the session [id].
String codeSessionPath(String id) => '/engineer-session/${Uri.encodeComponent(id)}';

/// Opens the chat [id]: a Code session on its Code page, any other chat on the chat page. The desktop
/// IDE has no chat page: there it only becomes the open chat, as before.
///
/// The caller watches [codeConversationIdsProvider] (for the row's icon, at least), so the answer is
/// here when the person taps.
void openConversation(BuildContext context, WidgetRef ref, String id) {
  final router = GoRouter.maybeOf(context);
  if (!isDesktopIde && router != null && ref.read(codeConversationIdsProvider).contains(id)) {
    router.push(codeSessionPath(id));
    return;
  }
  ref.read(activeConversationIdProvider.notifier).setSession(id);
  // Already there: going again would rebuild the page under the person's hands.
  if (!isDesktopIde && router != null && router.state.uri.path != '/chat') router.go('/chat');
}
