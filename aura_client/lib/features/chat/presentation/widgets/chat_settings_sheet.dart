/// The chat's settings in two places: the row of chips above an empty chat's box
/// ([ChatSettingsRow]), and, once the chat has started and that row is gone, the header's
/// settings button ([ChatSettingsButton]) and the sheet it opens ([showChatSettingsSheet]).
///
/// Every setting here is the same one the chips change: Knowledge, memory and tools
/// (`chatViewModelProvider`), the plan (`chatPlanChoiceProvider`), the model
/// (`chatModelChoiceProvider`) and the repository (`chatRepoChoiceProvider`).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../chat_view_model.dart';
import 'chat_composer.dart' show ContextOptionsButton;
import 'chat_model_chip.dart';
import 'chat_plan_sheet.dart';
import 'chat_repo_picker.dart';

/// Whether anything in this chat's settings differs from the defaults: a source switched off, a
/// plan or a model chosen, or a repository picked. The header's button shows a dot then.
bool chatSettingsChanged(WidgetRef ref, String conversationId) {
  final chat = ref.watch(chatViewModelProvider);
  return !chat.useRag ||
      !chat.useMemory ||
      !chat.useTools ||
      !ref.watch(chatPlanChoiceProvider(conversationId)).isAutomatic ||
      !ref.watch(chatModelChoiceProvider(conversationId)).isAutomatic ||
      ref.watch(chatRepoChoiceProvider(conversationId)) != null;
}

/// Sources & tools, the model and the repository, as one row of chips above the box. It scrolls
/// sideways when a phone is too narrow for all three.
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

/// The header's settings button, with a dot when [chatSettingsChanged].
class ChatSettingsButton extends ConsumerWidget {
  const ChatSettingsButton({super.key, required this.conversationId, this.color});

  final String conversationId;
  final Color? color;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    return IconButton(
      key: const ValueKey('chat-settings-button'),
      tooltip: context.l10n.chatSettingsTitle,
      icon: Badge(
        isLabelVisible: chatSettingsChanged(ref, conversationId),
        smallSize: 8,
        backgroundColor: palette.warning,
        child: Icon(Icons.tune, color: color ?? palette.textSecondary),
      ),
      onPressed: () => showChatSettingsSheet(context, conversationId),
    );
  }
}

Future<void> showChatSettingsSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ChatSettingsSheet(conversationId: conversationId),
  );
}

class ChatSettingsSheet extends ConsumerWidget {
  const ChatSettingsSheet({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final id = conversationId;
    final chat = ref.watch(chatViewModelProvider);
    final vm = ref.read(chatViewModelProvider.notifier);
    final model = ref.watch(chatModelChoiceProvider(id));
    final models = model.model == null
        ? const <CatalogModel>[]
        : ref.watch(modelSettingsProvider).asData?.value.models ?? const <CatalogModel>[];
    final planAutomatic = ref.watch(chatPlanChoiceProvider(id)).isAutomatic;
    final repo = ref.watch(chatRepoChoiceProvider(id));

    return SafeArea(
      child: SingleChildScrollView(
        key: const ValueKey('chat-settings-sheet'),
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              l10n.chatSettingsTitle,
              style: TextStyle(fontSize: 17, fontWeight: FontWeight.w600, color: palette.textPrimary),
            ),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatSettingsNote, style: TextStyle(fontSize: 13, color: palette.textSecondary)),
            const SizedBox(height: AuraSpacing.md),
            SwitchListTile(
              key: const ValueKey('chat-settings-knowledge'),
              contentPadding: EdgeInsets.zero,
              title: Text(l10n.chatToggleKnowledge),
              value: chat.useRag,
              onChanged: vm.setUseRag,
            ),
            SwitchListTile(
              key: const ValueKey('chat-settings-memory'),
              contentPadding: EdgeInsets.zero,
              title: Text(l10n.chatToggleMemory),
              value: chat.useMemory,
              onChanged: vm.setUseMemory,
            ),
            SwitchListTile(
              key: const ValueKey('chat-settings-tools'),
              contentPadding: EdgeInsets.zero,
              title: Text(l10n.chatToggleTools),
              value: chat.useTools,
              onChanged: vm.setUseTools,
            ),
            const Divider(),
            ListTile(
              key: const ValueKey('chat-settings-model'),
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.memory),
              title: Text(l10n.chatSettingsModel),
              subtitle: Text(chatModelChoiceLabel(context, model, models)),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => showChatModelSheet(context, id),
            ),
            ListTile(
              key: const ValueKey('chat-settings-plan'),
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.checklist),
              title: Text(l10n.chatPlanMenuItem),
              subtitle: planAutomatic ? Text(l10n.chatModelAutomatic) : null,
              trailing: const Icon(Icons.chevron_right),
              onTap: () => showChatPlanSheet(context, id),
            ),
            ListTile(
              key: const ValueKey('chat-settings-repo'),
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.folder_outlined),
              title: Text(l10n.chatRepoChip),
              subtitle: Text(repo ?? l10n.chatRepoNone, textDirection: repo == null ? null : TextDirection.ltr),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => showChatRepoSheet(context, id),
            ),
          ],
        ),
      ),
    );
  }
}

/// The top bar's second line once a chat has started: the model this chat uses and, when one is
/// picked, its repository ("Automatic · aura-ai ›"). Tapping it opens the same settings sheet as
/// [ChatSettingsButton], so the person can see what the chat runs on without opening anything.
class ChatSettingsSubtitle extends ConsumerWidget {
  const ChatSettingsSubtitle({super.key, required this.conversationId, this.fontSize = 12});

  final String conversationId;
  final double fontSize;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final choice = ref.watch(chatModelChoiceProvider(conversationId));
    final models = choice.model == null
        ? const <CatalogModel>[]
        : ref.watch(modelSettingsProvider).asData?.value.models ?? const <CatalogModel>[];
    final model = chatModelChoiceLabel(context, choice, models);
    final repo = ref.watch(chatRepoChoiceProvider(conversationId));
    final style = TextStyle(fontSize: fontSize, color: palette.textSecondary);
    return Semantics(
      button: true,
      label: context.l10n.chatSettingsTitle,
      child: InkWell(
        key: const ValueKey('chat-settings-subtitle'),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        onTap: () => showChatSettingsSheet(context, conversationId),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: LayoutBuilder(
            builder: (context, constraints) {
              final dir = Directionality.of(context);
              final scaler = MediaQuery.textScalerOf(context);
              // Measured as the Text below lays out: its style merged over the inherited one.
              final measured = DefaultTextStyle.of(context).style.merge(style);
              double widthOf(String text) {
                final painter = TextPainter(
                  text: TextSpan(text: text, style: measured),
                  maxLines: 1,
                  textDirection: dir,
                  textScaler: scaler,
                )..layout();
                final width = painter.width.ceilToDouble() + 1;
                painter.dispose();
                return width;
              }

              // The model keeps its whole name while there is room for it; the repository is what
              // shortens. Only a line too narrow for both cuts the model too.
              final chevron = fontSize + 4;
              final reserved = chevron +
                  (repo == null ? 0 : widthOf(_subtitleDot) + fontSize + 1 + 2 + _minRepoWidth);
              final needed = widthOf(model);
              final modelWidth = constraints.hasBoundedWidth
                  ? needed.clamp(0.0, (constraints.maxWidth - reserved).clamp(0.0, double.infinity))
                  : needed;
              return Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(
                    width: modelWidth,
                    child: Text(model, maxLines: 1, overflow: TextOverflow.ellipsis, style: style),
                  ),
                  if (repo != null) ...[
                    Text(_subtitleDot, style: style),
                    Icon(Icons.folder_outlined, size: fontSize + 1, color: palette.textSecondary),
                    const SizedBox(width: 2),
                    Flexible(
                      child: Text(repoShortName(repo), maxLines: 1, overflow: TextOverflow.ellipsis, style: style),
                    ),
                  ],
                  Icon(Icons.chevron_right, size: chevron, color: palette.textSecondary),
                ],
              );
            },
          ),
        ),
      ),
    );
  }
}

const _subtitleDot = ' · ';
// Room kept for the repository's first letters before the model's name is cut.
const _minRepoWidth = 24.0;
