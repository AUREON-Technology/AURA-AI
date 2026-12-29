// A message typed while a reply is running: the choice of when it goes (Send now, After this turn), and
// the bar that holds it until it has gone. One pair of widgets for Copilot's composer and the Code
// sessions, so a held message looks and behaves the same in each.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/session_steer.dart';
import '../chat_message_queue.dart';

/// Above a Code session's message box while a turn runs and something is typed: hand it to the turn
/// now, or keep it for after.
class SendWhileWorking extends StatelessWidget {
  const SendWhileWorking({super.key, required this.controller, required this.onNow, required this.onAfter});

  final TextEditingController controller;
  final VoidCallback onNow;
  final VoidCallback onAfter;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return ValueListenableBuilder<TextEditingValue>(
      valueListenable: controller,
      builder: (context, value, _) {
        final text = value.text.trim();
        if (text.isEmpty) return const SizedBox.shrink();
        final tooLong = text.length > kSteerMaxChars;
        return Padding(
          key: const ValueKey('send-while-working'),
          padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Wrap(
                spacing: AuraSpacing.sm,
                runSpacing: AuraSpacing.sm,
                children: [
                  // As wide as their words, so the two sit side by side.
                  IntrinsicWidth(
                    child: AuraButton(
                      key: const ValueKey('steer-send-now'),
                      label: l10n.codeSteerNow,
                      onPressed: tooLong ? null : onNow,
                    ),
                  ),
                  IntrinsicWidth(
                    child: AuraButton(
                      key: const ValueKey('chat-queue-button'),
                      label: l10n.codeSteerAfter,
                      variant: AuraButtonVariant.secondary,
                      onPressed: onAfter,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: AuraSpacing.xs),
              Text(
                tooLong ? l10n.codeSteerTooLong : l10n.codeSteerHint,
                key: const ValueKey('steer-hint'),
                style: TextStyle(fontSize: 12, color: palette.textSecondary),
              ),
            ],
          ),
        );
      },
    );
  }
}

/// The queued message above the field: what it is, whether it is still waiting for the reply or
/// was held back, and Send now, Edit and Remove. It never says the message was sent, except to the
/// running turn, once the server has it.
class QueuedMessageBar extends StatelessWidget {
  const QueuedMessageBar({
    super.key,
    required this.queued,
    required this.waiting,
    required this.onSendNow,
    required this.onEdit,
    required this.onRemove,
    this.onSteer,
  });

  final QueuedChatMessage queued;
  final bool waiting;
  final VoidCallback? onSendNow;
  final VoidCallback onEdit;
  final VoidCallback onRemove;

  /// Hands the message to the reply that is running; null where a reply takes none (Copilot).
  final VoidCallback? onSteer;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final status = waiting
        ? switch (queued.steer) {
            SteerState.none => l10n.chatQueuedWaiting,
            SteerState.sending => l10n.codeSteerSending,
            SteerState.sent => l10n.codeSteerSent,
            SteerState.failed => l10n.codeSteerFailed,
          }
        : (queued.held ? l10n.chatQueuedHeld : l10n.chatQueuedNotSent);
    // The run may already have the message, so taking it back here would only look as if it worked.
    final given = waiting && queued.givenToRun;
    final canSteer = waiting && onSteer != null && !given && queued.text.length <= kSteerMaxChars;
    return Container(
      key: const ValueKey('chat-queued-message'),
      margin: const EdgeInsets.only(bottom: AuraSpacing.sm),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        border: Border.all(color: queued.held ? palette.warning : palette.border),
        borderRadius: BorderRadius.circular(AuraRadius.md),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                queued.held ? Icons.pause_circle_outline : Icons.schedule_send_outlined,
                size: 18,
                color: queued.held ? palette.warning : palette.textSecondary,
              ),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  status,
                  key: const ValueKey('chat-queued-status'),
                  style: TextStyle(color: palette.textSecondary, fontSize: 13),
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.xs),
          Text(
            queued.text,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            textDirection: directionOfText(queued.text) ?? Directionality.of(context),
            style: TextStyle(color: palette.textPrimary),
          ),
          Wrap(
            spacing: AuraSpacing.sm,
            children: [
              if (canSteer)
                TextButton(
                  key: const ValueKey('queued-steer'),
                  onPressed: onSteer,
                  child: Text(l10n.codeSteerNow),
                ),
              if (!waiting)
                TextButton(
                  key: const ValueKey('chat-queued-send-now'),
                  onPressed: onSendNow,
                  child: Text(l10n.chatQueuedSendNow),
                ),
              if (!given) ...[
                TextButton(key: const ValueKey('chat-queued-edit'), onPressed: onEdit, child: Text(l10n.chatQueuedEdit)),
                TextButton(
                  key: const ValueKey('chat-queued-remove'),
                  onPressed: onRemove,
                  child: Text(l10n.chatQueuedRemove),
                ),
              ],
            ],
          ),
        ],
      ),
    );
  }
}
