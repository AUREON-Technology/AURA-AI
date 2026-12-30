import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/chat_repository.dart';
import '../../data/chat_session_status.dart';
import '../../data/chats_list_activity.dart';
import '../chats_list_grouping.dart';
import '../open_conversation.dart';
import 'chat_sidebar.dart';

/// The way back to the chat before this one, on a phone's Home: every opening starts a new chat, so
/// the last one stays one tap away. It names that chat and the time of its newest message, and says
/// when it needs the person or stopped before it finished. Nothing when there is no earlier chat.
class ContinueLastChat extends ConsumerWidget {
  const ContinueLastChat({super.key, required this.activeSessionId});

  final String activeSessionId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final sessions = ref.watch(conversationsStreamProvider).value ?? const <String>[];
    // Until the titles and settings are read, an archived chat could show, or a chat under its id.
    final titles = ref.watch(conversationTitlesProvider).value;
    final settings = ref.watch(conversationSettingsProvider).value;
    if (titles == null || settings == null) return const SizedBox.shrink();
    // The newest first, as the Chats list has them.
    final last = sessions
        .where((s) => s != activeSessionId && !(settings[s]?.archived ?? false))
        .firstOrNull;
    if (last == null) return const SizedBox.shrink();

    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final title = conversationLabel(l10n, last, titles, settings);
    final badge = chatStatusBadge(l10n, ref.watch(chatSessionStatusesProvider)[last]);
    final at = ref.watch(chatsListActivityProvider).value?[last]?.at;
    final time = at == null
        ? null
        : chatsListTimeLabel(
            at,
            ref.watch(chatsListClockProvider)(),
            l10n.localeName,
            use24Hour: MediaQuery.alwaysUse24HourFormatOf(context),
          );
    void open() => openConversation(context, ref, last);
    final line = l10n.chatContinueNamed(title);

    return Semantics(
      button: true,
      label: [line, ?badge?.label, ?time].join('. '),
      excludeSemantics: true,
      onTap: open,
      child: InkWell(
        key: const ValueKey('home-continue-last-chat'),
        borderRadius: BorderRadius.circular(AuraRadius.lg),
        onTap: open,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 44),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(
                  child: Text(
                    line,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 14, color: palette.textSecondary),
                  ),
                ),
                if (badge != null) ...[const SizedBox(width: AuraSpacing.sm), badge],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
