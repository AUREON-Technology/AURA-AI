/// Which conversations' next send relays a message the phone sent over Remote Control.
///
/// The Desktop IDE sends a phone's message into its chat with its own desktop token. Without a
/// mark, the server would take that turn as typed at the desk and skip the phone's rules. The chat
/// repository sets the link here for exactly one send and the stream client consumes it when it
/// builds the request (`remote_link_id`), so the server runs the turn with the remote origin: its
/// side effects on this computer are held for approval, and the daemon applies its own Remote
/// Control and terminal switches. Read from a provider rather than passed down, so the stream
/// client keeps the signature every caller and test double has (like the model confirmation).
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

class ChatRemoteRelays extends Notifier<Map<String, String>> {
  @override
  Map<String, String> build() => const {};

  void set(String conversationId, String linkId) =>
      state = {...state, conversationId: linkId};

  /// The link [conversationId]'s send relays, or null; clears it either way.
  String? consume(String conversationId) {
    final link = state[conversationId];
    if (link == null) return null;
    state = {...state}..remove(conversationId);
    return link;
  }
}

final chatRemoteRelaysProvider =
    NotifierProvider<ChatRemoteRelays, Map<String, String>>(ChatRemoteRelays.new);
