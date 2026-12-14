import 'package:flutter_riverpod/flutter_riverpod.dart';

// The persona the chat is currently talking to. Lives here, not with the old per-agent custom
// instructions that shared its file: those were never sent to the backend (it takes the persona's
// prompt from its own registry), had no caller, and were removed with their Drift table.

/// The persona id that asks the server to pick the agent for each turn (ADR-079): it chooses the
/// lead agent, and any helpers, from what the message asks. Chat screens send it by default; only
/// a surface that pins a persona (the desktop Engineer panel) sets another id.
const kAutoAgentId = 'auto';

// The persona the chat sends with each turn: [kAutoAgentId] unless a surface pinned one.
class ActiveAgent extends Notifier<String> {
  @override
  String build() => kAutoAgentId;
  void setAgent(String agentId) => state = agentId;

  /// Puts back [previous] only while the persona is still [expected], so a surface that
  /// borrowed the app-wide persona (the desktop Engineer panel) hands it back on close without
  /// overriding a choice the user made in the meantime.
  void restoreIfStill(String expected, String previous) {
    if (state == expected) state = previous;
  }
}

final activeAgentIdProvider = NotifierProvider<ActiveAgent, String>(() {
  return ActiveAgent();
});
