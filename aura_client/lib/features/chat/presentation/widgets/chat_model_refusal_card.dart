import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart' show modelBackAt;
import 'package:aura_client/l10n/l10n.dart';

import '../../data/chat_connection_error.dart';

/// The way on a [ChatModelRefusalCard] offers.
enum ChatModelWayOn { retry, automatic, another, newChat }

/// The card for a turn the model the person chose did not answer: what happened in plain words, and
/// what they can do. AURA never puts another model in its place by itself, so each way on is a button.
class ChatModelRefusalCard extends StatelessWidget {
  const ChatModelRefusalCard({
    super.key,
    required this.refusal,
    required this.canRetry,
    required this.onWayOn,
    this.offerNewChat = true,
    this.now = DateTime.now,
  });

  final ChatModelRefusal refusal;

  /// False once a later message followed this one.
  final bool canRetry;
  final ValueChanged<ChatModelWayOn> onWayOn;

  /// Off in the Code screens, where a new chat would not have the session's work.
  final bool offerNewChat;
  final DateTime Function() now;

  (IconData, String, String, List<(ChatModelWayOn, String)>) _content(BuildContext context) {
    final l10n = context.l10n;
    final name = refusal.name;
    final automatic = (ChatModelWayOn.automatic, l10n.chatModelUseAutomatic);
    final another = (ChatModelWayOn.another, l10n.chatModelPickAnother);
    final retry = (ChatModelWayOn.retry, l10n.chatModelRetry);
    switch (refusal.reason) {
      case ChatModelRefusal.private:
        return (
          Icons.lock_outline,
          l10n.chatModelPrivateTitle,
          offerNewChat ? l10n.chatModelPrivateBody(name) : l10n.chatModelPrivateBodyHere(name),
          [if (offerNewChat) (ChatModelWayOn.newChat, l10n.chatModelNewChat(name)), automatic],
        );
      case 'not_offered':
        return (
          Icons.block,
          l10n.chatModelGoneTitle(name),
          l10n.chatModelGoneBody,
          [(ChatModelWayOn.automatic, l10n.chatModelSendAutomatic), another],
        );
      case 'limit_reached' || 'user_quota_tpd':
        final at = refusal.retryAt;
        if (at != null && !at.isAfter(now())) {
          return (Icons.schedule, l10n.chatModelLimitTitle(name), l10n.chatModelSavedBody, [retry, automatic]);
        }
        return (
          Icons.schedule,
          l10n.chatModelLimitTitle(name),
          at == null ? l10n.chatModelSavedBody : l10n.chatModelLimitBody(modelBackAt(context, at, now: now())),
          [automatic, another],
        );
      case 'modality_unsupported' || 'third_party_image':
        return (Icons.block, l10n.chatModelCantTitle(name), l10n.chatModelCantPictures, [automatic, another]);
      case 'context_window_too_small':
        return (Icons.block, l10n.chatModelCantTitle(name), l10n.chatModelCantLength, [automatic, another]);
      case 'workload_not_allowed' || 'no_tool_support' || 'no_json_mode' || 'not_local' || 'language_unsupported':
        return (Icons.block, l10n.chatModelCantTitle(name), l10n.chatModelCantWork, [automatic, another]);
      default:
        return (Icons.cloud_off, l10n.chatModelDownTitle(name), l10n.chatModelSavedBody, [retry, automatic]);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final (icon, title, body, ways) = _content(context);
    return AuraCard(
      key: const Key('chat-model-refusal'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, color: palette.warning, size: 20),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  title,
                  style: TextStyle(fontWeight: FontWeight.bold, color: palette.textPrimary, fontSize: 14),
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.sm),
          Text(
            canRetry ? body : context.l10n.chatRetryOnlyLatestTurn,
            style: TextStyle(color: palette.textSecondary, fontSize: 13, height: 1.4),
          ),
          if (canRetry) ...[
            const SizedBox(height: AuraSpacing.md),
            Wrap(
              spacing: AuraSpacing.sm,
              runSpacing: AuraSpacing.sm,
              children: [
                for (final (index, (way, label)) in ways.indexed)
                  AuraButton(
                    key: Key('chat-model-way-${way.name}'),
                    label: label,
                    variant: index == 0 ? AuraButtonVariant.primary : AuraButtonVariant.secondary,
                    onPressed: () => onWayOn(way),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
