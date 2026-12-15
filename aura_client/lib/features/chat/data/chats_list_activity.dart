import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';

/// When a chat last moved and what it last said: what the Chats list needs to put a chat under
/// Today, Yesterday or Earlier and to show a line of it under its title.
class ChatActivity {
  const ChatActivity({required this.at, this.preview});

  /// The newest message's time, local.
  final DateTime at;

  /// The newest message on one line, or null when it has no readable text yet (a reply that has
  /// not started, or only images).
  final String? preview;
}

/// Every chat's newest message at once, by conversation id. One query for the whole list, as
/// `ChatRepository.watchConversationTitles` is, and mapped through the table so the encrypted
/// `content` column is decrypted the same way as everywhere else. Only this device's rows: a chat
/// whose messages have not synced yet is simply absent, and the list files it under Earlier.
Stream<Map<String, ChatActivity>> watchChatsListActivity(AppDatabase db) {
  return db
      .customSelect(
        'SELECT m.* FROM messages m WHERE m.created_at = '
        '(SELECT MAX(f.created_at) FROM messages f WHERE f.conversation_id = m.conversation_id)',
        readsFrom: {db.messages},
      )
      .watch()
      .map((rows) {
    final latest = <String, ChatActivity>{};
    for (final row in rows) {
      final message = db.messages.map(row.data);
      final activity = ChatActivity(at: message.createdAt.toLocal(), preview: chatPreviewFrom(message.content));
      final existing = latest[message.conversationId];
      // Two newest messages with the same timestamp: keep one, preferring one with text.
      if (existing == null || (existing.preview == null && activity.preview != null)) {
        latest[message.conversationId] = activity;
      }
    }
    return latest;
  });
}

/// Every chat's newest message (see [watchChatsListActivity]).
final chatsListActivityProvider = StreamProvider.autoDispose<Map<String, ChatActivity>>((ref) {
  return watchChatsListActivity(ref.watch(databaseProvider));
});

/// The line the Chats list shows under a chat's title for a message [content]: its text (not the
/// "[N images attached]" marker), without the Markdown marks that would show as symbols (code
/// fences, backticks, bold stars, heading and quote marks), on one line, at most [maxLength]
/// characters. Null when nothing readable is left.
String? chatPreviewFrom(String content, {int maxLength = 140}) {
  final text = splitImagesNote(content)
      .text
      .replaceAll('```', ' ')
      .replaceAll('`', '')
      .replaceAll('**', '')
      .replaceAll(RegExp(r'^\s{0,3}(#{1,6}|>)\s+', multiLine: true), '')
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim();
  if (text.isEmpty) return null;
  if (text.length <= maxLength) return text;
  return '${text.substring(0, maxLength - 1).trimRight()}…';
}
