import 'package:aura_client/core/locale/text_direction.dart';
import 'package:flutter/foundation.dart' show kIsWeb, visibleForTesting;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/web_capabilities.dart';

import '../../data/agents_repository.dart';
import '../../data/chat_repository.dart';
import '../chat_view_model.dart';
import 'enter_to_send.dart';
import 'chat_document_upload.dart';
import 'chat_image_attachments.dart';
import 'chat_model_chip.dart';
import 'chat_plan_sheet.dart';
import 'voice_recorder_button.dart';
import 'package:aura_client/l10n/l10n.dart';

class ChatComposer extends ConsumerWidget {
  final TextEditingController controller;
  final bool isMobile;
  final VoidCallback onSend;

  /// The conversation this composer writes to, and the persona that answers there. Its lock,
  /// Stop button and attachments are that conversation's alone.
  final String conversationId;
  final String agentId;

  const ChatComposer({
    super.key,
    required this.controller,
    required this.isMobile,
    required this.onSend,
    required this.conversationId,
    required this.agentId,
    this.enabled = true,
    @visibleForTesting this.isWeb = kIsWeb,
  });

  /// Whether this is the browser build, where Enter's meaning follows the input mode.
  final bool isWeb;

  /// False while the screen says sending cannot work right now (its computer is offline).
  final bool enabled;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final chat = ref.watch(chatViewModelProvider);
    final isStreaming = ref.watch(streamingMessageIdProvider(conversationId)) != null;
    final locked = !enabled || chat.composerLocked(conversationId, isStreaming: isStreaming);
    final (personaLabel, _) = personaDisplay(agentId);
    if (kIsWeb) InputModeTracker.instance.ensureStarted();

    // Rebuilds when the input mode flips (a finger after a mouse, or a physical key seen), since
    // Enter's meaning, the hint under it and the keyboard's action key all follow it.
    return ListenableBuilder(
      listenable: InputModeTracker.instance,
      builder: (context, _) =>
          _buildComposer(context, ref, locked: locked, isStreaming: isStreaming, personaLabel: personaLabel),
    );
  }

  Widget _buildComposer(
    BuildContext context,
    WidgetRef ref, {
    required bool locked,
    required bool isStreaming,
    required String personaLabel,
  }) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final enterSends = enterSendsMessage(width: MediaQuery.of(context).size.width, isWeb: isWeb);

    return Container(
      // Phones give the conversation the room.
      padding: EdgeInsets.all(isMobile ? AuraSpacing.md : AuraSpacing.xl),
      decoration: BoxDecoration(border: Border(top: BorderSide(color: palette.border, width: 1))),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          PendingImagesStrip(conversationId: conversationId, enabled: !locked),
          if (ref.watch(pendingChatImagesProvider(conversationId)).isNotEmpty)
            const SizedBox(height: AuraSpacing.sm),
          Row(
            // Send stays at the bottom edge as the field grows to several lines.
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              ContextOptionsButton(enabled: !locked, conversationId: conversationId),
              LayoutBuilder(
                builder: (context, c) => ChatModelChip(
                  conversationId: conversationId,
                  enabled: !locked,
                  compact: isMobile || c.maxWidth < 560,
                ),
              ),
              AttachImageButton(conversationId: conversationId, enabled: !locked),
              AttachDocumentButton(enabled: !locked),
              Expanded(
                // Arabic typed into an English app reads right-to-left, and English or code typed
                // into an Arabic app left-to-right: the field follows its own first strong letter.
                child: ValueListenableBuilder<TextEditingValue>(
                  valueListenable: controller,
                  builder: (context, value, _) => EnterToSend(
                    controller: controller,
                    enabled: !locked && enterSends,
                    onSend: onSend,
                    child: TextField(
                      controller: controller,
                      textDirection: directionOfText(value.text) ?? Directionality.of(context),
                      enabled: !locked,
                      // A prompt can run to several paragraphs (pasted code, a spec): the field
                      // grows to six lines and then scrolls. Where Enter sends, Shift+Enter
                      // breaks the line; elsewhere Enter breaks it and Send sends.
                      minLines: 1,
                      maxLines: 6,
                      keyboardType: TextInputType.multiline,
                      textInputAction: enterSends ? TextInputAction.send : TextInputAction.newline,
                      decoration: InputDecoration(
                        // "Waiting" only while a reply is on the way, not when sending is off.
                        hintText: locked && enabled
                            ? l10n.chatComposerWaiting(personaLabel)
                            : (enterSends
                                ? l10n.chatComposerHint(personaLabel)
                                : l10n.chatComposerHintShort(personaLabel)),
                      ),
                      style: TextStyle(color: palette.textPrimary),
                    ),
                  ),
                ),
              ),
              if (voiceNoteAvailable())
                VoiceRecorderButton(
                  enabled: !locked,
                  onTranscribed: (text) {
                    final existing = controller.text;
                    controller.text = existing.isEmpty ? text : '$existing $text';
                    controller.selection = TextSelection.collapsed(offset: controller.text.length);
                  },
                ),
              const SizedBox(width: AuraSpacing.lg),
              Container(
                decoration: BoxDecoration(gradient: palette.brandGradient, borderRadius: BorderRadius.circular(AuraRadius.md)),
                // While a response streams, Send becomes Stop: it unlocks the chat at once and
                // keeps whatever text already arrived (F-31).
                child: isStreaming
                    ? IconButton(
                        key: const ValueKey('chat-stop-button'),
                        tooltip: l10n.chatStopGenerating,
                        icon: Icon(Icons.stop_rounded, color: palette.onBrand),
                        onPressed: () => ref.read(chatRepositoryProvider).stopStreaming(conversationId),
                      )
                    : IconButton(
                        tooltip: l10n.chatSend,
                        icon: Icon(Icons.send, color: palette.onBrand),
                        onPressed: locked ? null : onSend,
                      ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Knowledge, Memory and Tools for the next turn, folded into one menu in the input row (audit F5).
/// They used to be three chips above the field, always on screen, which made the composer three
/// rows tall on a phone for settings most turns never change. A dot on the button says when one
/// of them is off, so a turn that will not search knowledge is still visible before sending.
///
/// With a [conversationId] the menu also opens the plan sheet (plan mode and definition of done,
/// `chat_plan_sheet.dart`); the dot then also says when this chat is not on Automatic or has a
/// definition of done waiting for its next message.
class ContextOptionsButton extends ConsumerWidget {
  const ContextOptionsButton({super.key, required this.enabled, this.conversationId});

  final bool enabled;
  final String? conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final chat = ref.watch(chatViewModelProvider);
    final vm = ref.read(chatViewModelProvider.notifier);
    final id = conversationId;
    final planChanged = id != null && !ref.watch(chatPlanChoiceProvider(id)).isAutomatic;
    final anyOff = !chat.useRag || !chat.useMemory || !chat.useTools;

    return MenuAnchor(
      menuChildren: [
        CheckboxMenuButton(
          key: const ValueKey('chat-option-knowledge'),
          value: chat.useRag,
          onChanged: (v) => vm.setUseRag(v ?? true),
          child: Text(l10n.chatToggleKnowledge),
        ),
        CheckboxMenuButton(
          key: const ValueKey('chat-option-memory'),
          value: chat.useMemory,
          onChanged: (v) => vm.setUseMemory(v ?? true),
          child: Text(l10n.chatToggleMemory),
        ),
        CheckboxMenuButton(
          key: const ValueKey('chat-option-tools'),
          value: chat.useTools,
          onChanged: (v) => vm.setUseTools(v ?? true),
          child: Text(l10n.chatToggleTools),
        ),
        if (id != null)
          MenuItemButton(
            key: const ValueKey('chat-option-plan'),
            leadingIcon: const Icon(Icons.checklist, size: 18),
            onPressed: () => showChatPlanSheet(context, id),
            child: Text(l10n.chatPlanMenuItem),
          ),
      ],
      builder: (context, controller, _) => IconButton(
        key: const ValueKey('chat-options-button'),
        tooltip: l10n.chatSourcesAndTools,
        onPressed: enabled ? () => controller.isOpen ? controller.close() : controller.open() : null,
        icon: Badge(
          isLabelVisible: anyOff || planChanged,
          smallSize: 8,
          backgroundColor: palette.warning,
          child: Icon(Icons.tune, color: palette.textSecondary),
        ),
      ),
    );
  }
}
