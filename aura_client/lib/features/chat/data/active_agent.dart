import 'package:flutter_riverpod/flutter_riverpod.dart';

// The persona the chat is currently talking to. Lives here, not with the old per-agent custom
// instructions that shared its file: those were never sent to the backend (it takes the persona's
// prompt from its own registry), had no caller, and were removed with their Drift table.
// Current selected active agent for chat
class ActiveAgent extends Notifier<String> {
  @override
  String build() => 'orchestrator';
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
