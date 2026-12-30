/// Sources and tools, the model and the repository as chips above the message box, for a panel that
/// has no chat header and too little width for them inside the box (the desktop AI panel).
library;

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';

import 'chat_composer.dart' show ContextOptionsButton;
import 'chat_model_chip.dart';
import 'chat_repo_picker.dart';

/// It scrolls sideways when the panel is too narrow for all three.
class ChatSettingsRow extends StatelessWidget {
  const ChatSettingsRow({super.key, required this.conversationId, required this.enabled});

  final String conversationId;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      key: const ValueKey('chat-settings-row'),
      scrollDirection: Axis.horizontal,
      child: Row(
        children: [
          ContextOptionsButton(enabled: enabled, conversationId: conversationId, labelled: true),
          const SizedBox(width: AuraSpacing.sm),
          ChatModelChip(conversationId: conversationId, enabled: enabled),
          const SizedBox(width: AuraSpacing.sm),
          ChatRepoChip(conversationId: conversationId, enabled: enabled),
        ],
      ),
    );
  }
}
