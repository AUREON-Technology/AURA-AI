/// The agent that answered a conversation's last turn, for the next automatic turn (ADR-079).
///
/// A chat that lets the server pick the agent (`agent: "auto"`) sends `previous_agent`, so a short
/// follow-up ("and next week?") stays with the agent that just answered. The chat repository sets
/// it here for exactly one send and the stream client consumes it when it builds the request. Read
/// from a provider rather than passed down, so the stream client keeps the signature every caller
/// and test double has (like the Remote Control relay).
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

class ChatPreviousAgents extends Notifier<Map<String, String>> {
  @override
  Map<String, String> build() => const {};

  void set(String conversationId, String agentId) => state = {...state, conversationId: agentId};

  /// The agent that answered [conversationId]'s last turn, or null; clears it either way.
  String? consume(String conversationId) {
    final agent = state[conversationId];
    if (agent == null) return null;
    state = {...state}..remove(conversationId);
    return agent;
  }
}

final chatPreviousAgentsProvider =
    NotifierProvider<ChatPreviousAgents, Map<String, String>>(ChatPreviousAgents.new);
