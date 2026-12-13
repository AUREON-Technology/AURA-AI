/// The IDE chat panel's unsent prompt, kept outside the panel (IDE-7).
///
/// The panel's [TextEditingController] lives in its widget state, and the panel is removed from
/// the tree whenever the secondary sidebar is closed or toggled, and rebuilt when its layout
/// changes. A prompt typed but not sent went with it. The text is mirrored here instead, keyed by
/// the conversation it was typed in, so it comes back when the panel does and when the user
/// returns to that conversation from another one.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

/// The unsent text of one conversation's composer. Empty when there is none.
class AgentDraft extends Notifier<String> {
  AgentDraft(this.conversationId);

  final String conversationId;

  @override
  String build() => '';

  /// Mirrors the composer's current text.
  void setText(String text) {
    if (state != text) state = text;
  }

  void clear() => setText('');
}

/// Not auto-disposed on purpose: nothing watches a draft while the panel is closed, and that is
/// exactly when it has to survive. One short string per conversation typed into this run.
final agentDraftProvider = NotifierProvider.family<AgentDraft, String, String>(
  (conversationId) => AgentDraft(conversationId),
);
