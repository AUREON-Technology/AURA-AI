// The chat's model chip and sheet, and the question before sending a chat to a model above its limit.
//
// The chip sits in the composer and shows what this conversation will use: Automatic (the saved
// preferences), a routing policy, or one named model. Tapping it opens the sheet. The choice is
// for this conversation only (core/ai/chat_model_choice.dart). Which models exist, and who runs
// them, comes from `GET /models`, the same catalog Settings shows.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart' show catalogModelLine, routingPolicyLabel;
import 'package:aura_client/l10n/l10n.dart';

import '../../data/chat_repository.dart';

/// What the chip says for [choice]: the model's own name when it is in [models], else its id.
String chatModelChoiceLabel(BuildContext context, ChatModelChoice choice, List<CatalogModel> models) {
  final l10n = context.l10n;
  if (choice.model != null) {
    for (final m in models) {
      if (m.id == choice.model) return m.displayName;
    }
    return choice.name ?? choice.model!;
  }
  if (choice.routingPolicy != null) return routingPolicyLabel(context, choice.routingPolicy!);
  if (choice.requireLocal) return l10n.modelLocal;
  return l10n.chatModelAutomatic;
}

class ChatModelChip extends ConsumerWidget {
  const ChatModelChip({super.key, required this.conversationId, this.enabled = true, this.compact = false, this.coding = false});

  final String conversationId;
  final bool enabled;

  /// Icon only: for a composer too narrow for a labelled chip (the desktop AI panel).
  final bool compact;

  /// Whether this conversation does coding work ([ChatModelSheet.coding]).
  final bool coding;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final choice = ref.watch(chatModelChoiceProvider(conversationId));
    // The catalog is only needed to name a pinned model; an automatic chat never loads it here.
    final models = choice.model == null
        ? const <CatalogModel>[]
        : ref.watch(modelSettingsProvider).asData?.value.models ?? const <CatalogModel>[];
    final label = chatModelChoiceLabel(context, choice, models);
    final pinned = choice.model != null;
    if (compact) {
      return IconButton(
        key: const Key('chat-model-chip'),
        tooltip: '${l10n.chatModelChipTooltip}: $label',
        icon: Badge(
          isLabelVisible: !choice.isAutomatic,
          smallSize: 8,
          child: Icon(pinned ? Icons.push_pin_outlined : Icons.memory, color: palette.textSecondary),
        ),
        onPressed: enabled ? () => showChatModelSheet(context, conversationId, coding: coding) : null,
      );
    }
    return Tooltip(
      message: l10n.chatModelChipTooltip,
      child: ActionChip(
        key: const Key('chat-model-chip'),
        avatar: Icon(pinned ? Icons.push_pin_outlined : Icons.memory, size: 16, color: palette.textSecondary),
        label: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 140),
          child: Text(label, overflow: TextOverflow.ellipsis, maxLines: 1),
        ),
        onPressed: enabled ? () => showChatModelSheet(context, conversationId, coding: coding) : null,
      ),
    );
  }
}

/// Opens the picker: a sheet on a phone, and on a wide screen a panel beside what was tapped
/// ([context]'s own box). [coding] lists only the models that can be chosen for coding work.
Future<void> showChatModelSheet(BuildContext context, String conversationId, {bool coding = false}) {
  if (MediaQuery.sizeOf(context).width < _panelBreakpoint) {
    return showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => ChatModelSheet(conversationId: conversationId, coding: coding),
    );
  }
  final box = context.findRenderObject();
  final anchor = box is RenderBox && box.hasSize ? box.localToGlobal(Offset.zero) & box.size : null;
  return showDialog<void>(
    context: context,
    barrierColor: Colors.transparent,
    builder: (dialog) => CustomSingleChildLayout(
      delegate: _BesideAnchor(anchor),
      child: Material(
        key: const Key('chat-model-panel'),
        color: Theme.of(dialog).colorScheme.surface,
        elevation: 12,
        clipBehavior: Clip.antiAlias,
        borderRadius: BorderRadius.circular(AuraRadius.lg),
        child: Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.lg),
          child: ChatModelSheet(conversationId: conversationId, coding: coding),
        ),
      ),
    ),
  );
}

const _panelBreakpoint = 768.0;

/// Above the anchor when there is more room there, else below it, and always inside the window.
class _BesideAnchor extends SingleChildLayoutDelegate {
  const _BesideAnchor(this.anchor);

  final Rect? anchor;
  static const _width = 420.0;
  static const _gap = 8.0;

  bool _above(Size window) => anchor != null && anchor!.top >= window.height - anchor!.bottom;

  @override
  BoxConstraints getConstraintsForChild(BoxConstraints constraints) {
    final window = constraints.biggest;
    final a = anchor;
    final room = a == null ? window.height : (_above(window) ? a.top : window.height - a.bottom);
    return BoxConstraints(
      maxWidth: _width.clamp(0, window.width - 2 * _gap),
      // A button in the middle of a short window leaves little on either side: then it may overlap.
      maxHeight: (room - 2 * _gap).clamp((window.height * 0.6).clamp(0, 480), window.height - 2 * _gap),
    );
  }

  @override
  Offset getPositionForChild(Size window, Size child) {
    final a = anchor;
    if (a == null) return Offset((window.width - child.width) / 2, (window.height - child.height) / 2);
    final top = _above(window) ? a.top - _gap - child.height : a.bottom + _gap;
    // Under or over the button, growing towards the side with more room.
    final left = a.center.dx > window.width / 2 ? a.right - child.width : a.left;
    return Offset(
      left.clamp(_gap, window.width - child.width - _gap),
      top.clamp(_gap, window.height - child.height - _gap),
    );
  }

  @override
  bool shouldRelayout(_BesideAnchor old) => old.anchor != anchor;
}

class ChatModelSheet extends ConsumerWidget {
  const ChatModelSheet({super.key, required this.conversationId, this.coding = false});

  final String conversationId;

  /// Whether what is chosen here does coding work: only models allowed to are listed.
  final bool coding;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final choice = ref.watch(chatModelChoiceProvider(conversationId));
    final forNewChats = ref.watch(chatModelForNewChatsProvider);
    final view = ref.watch(modelSettingsProvider);

    // A switch that is on follows the choice, so the two never say different things.
    final usedForNewChats = !choice.isAutomatic && forNewChats == choice;
    void pick(ChatModelChoice next) {
      ref.read(chatModelChoiceProvider(conversationId).notifier).choose(next);
      if (usedForNewChats) ref.read(chatModelForNewChatsProvider.notifier).set(next);
    }

    final loaded = view.asData?.value;
    final models = [
      for (final m in loaded?.models ?? const <CatalogModel>[])
        if (!coding || m.coding) m,
    ];
    final policies = loaded?.routingPolicies ?? const <String>[];
    final small = Theme.of(context).textTheme.bodySmall;

    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.85),
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          children: [
            Text(l10n.chatModelSheetTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatModelSheetIntro, style: small),
            const SizedBox(height: AuraSpacing.md),
            _Option(
              optionKey: const Key('chat-model-option-automatic'),
              selected: choice.isAutomatic,
              title: l10n.chatModelAutomatic,
              subtitle: l10n.chatModelAutomaticDesc,
              tag: l10n.chatModelTagDefault,
              onTap: () => pick(ChatModelChoice.automatic),
            ),
            if (view.hasError)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                child: Text(l10n.chatModelLoadFailed, key: const Key('chat-model-load-failed')),
              ),
            if (choice.model != null && loaded != null && !models.any((m) => m.id == choice.model))
              _Option(
                optionKey: Key('chat-model-option-model-${choice.model}'),
                selected: true,
                title: l10n.chatModelNotListed(choice.name ?? choice.model!),
                onTap: () {},
              ),
            for (final m in models)
              _Option(
                optionKey: Key('chat-model-option-model-${m.id}'),
                selected: choice.model == m.id,
                title: m.displayName,
                subtitle: catalogModelLine(context, m),
                tag: switch (m.pace) {
                  'fast' => l10n.chatModelTagFast,
                  'balanced' => l10n.chatModelTagBalanced,
                  'strong' => l10n.chatModelTagStrong,
                  _ => null,
                },
                faded: m.backAt != null || !m.available,
                onTap: () => pick(ChatModelChoice(model: m.id, name: m.displayName)),
              ),
            if (coding && loaded != null && models.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                child: Text(l10n.chatModelNoneForCoding, key: const Key('chat-model-none-for-coding')),
              ),
            if (choice.model != null)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.sm),
                child: Text(l10n.chatModelPinnedNote, style: small),
              ),
            SwitchListTile(
              key: const Key('chat-model-for-new-chats'),
              contentPadding: EdgeInsets.zero,
              title: Text(l10n.chatModelUseForNewChats),
              value: usedForNewChats,
              // New chats already start on Automatic.
              onChanged: choice.isAutomatic
                  ? null
                  : (on) => ref
                      .read(chatModelForNewChatsProvider.notifier)
                      .set(on ? choice : ChatModelChoice.automatic),
            ),
            if (policies.isNotEmpty)
              ExpansionTile(
                key: const Key('chat-model-how-automatic'),
                tilePadding: EdgeInsets.zero,
                shape: const Border(),
                collapsedShape: const Border(),
                initiallyExpanded: choice.model == null && !choice.isAutomatic,
                title: Text(l10n.chatModelHowAutomaticChooses),
                children: [
                  for (final p in policies)
                    _Option(
                      optionKey: Key('chat-model-option-policy-$p'),
                      selected: choice.model == null && choice.routingPolicy == p,
                      title: routingPolicyLabel(context, p),
                      onTap: () => pick(ChatModelChoice(routingPolicy: p, requireLocal: choice.requireLocal)),
                    ),
                  SwitchListTile(
                    key: const Key('chat-model-require-local'),
                    contentPadding: EdgeInsets.zero,
                    title: Text(l10n.modelPrefsRequireLocal),
                    subtitle: loaded!.anyLocalModel ? null : Text(l10n.modelPrefsRequireLocalNone),
                    value: choice.model == null && choice.requireLocal,
                    onChanged: !loaded.anyLocalModel
                        ? null
                        : (on) => pick(ChatModelChoice(routingPolicy: choice.routingPolicy, requireLocal: on)),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _Option extends StatelessWidget {
  const _Option({
    required this.optionKey,
    required this.selected,
    required this.title,
    required this.onTap,
    this.subtitle,
    this.tag,
    this.faded = false,
  });

  final Key optionKey;
  final bool selected;
  final String title;
  final String? subtitle;

  /// One word at the end of the row: how the model works.
  final String? tag;

  /// It cannot answer right now. It can still be chosen: it may be back by the next message.
  final bool faded;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => ListTile(
        key: optionKey,
        contentPadding: EdgeInsets.zero,
        selected: selected,
        leading: Icon(selected ? Icons.radio_button_checked : Icons.radio_button_unchecked),
        title: Text(title, style: faded ? TextStyle(color: AuraPalette.of(context).textSecondary) : null),
        subtitle: subtitle == null || subtitle!.isEmpty ? null : Text(subtitle!),
        trailing: tag == null
            ? null
            : Text(tag!, style: TextStyle(fontSize: 12, color: AuraPalette.of(context).textSecondary)),
        onTap: onTap,
      );
}

// ---------------------------------------------------------------------------------------------
// The question after a refusal

String _classLabel(BuildContext context, String? classification) {
  final l10n = context.l10n;
  return switch (classification) {
    'public' => l10n.chatModelClassPublic,
    'internal' => l10n.chatModelClassInternal,
    'sensitive' => l10n.chatModelClassSensitive,
    final other? => other,
    null => l10n.chatModelClassSensitive,
  };
}

/// Wraps a chat surface so a refusal from the model the person chose ([chatModelPromptProvider])
/// shows its question: confirm sending, or pick another way. The surface that is showing takes the
/// prompt first, like [EngineerConsentPromptListener].
class ChatModelPromptListener extends ConsumerWidget {
  const ChatModelPromptListener({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.listen<ChatModelPrompt?>(chatModelPromptProvider, (_, next) {
      if (next == null) return;
      // After the frame: the stream that produced the refusal is released first, and a resend is
      // dropped while one is still marked in flight.
      WidgetsBinding.instance.addPostFrameCallback((_) async {
        if (!context.mounted) return;
        final prompt = ref.read(chatModelPromptProvider.notifier).take();
        if (prompt == null) return;
        await showChatModelPrompt(context, ref, prompt);
      });
    });
    return child;
  }
}

enum _PromptAnswer { confirm, automatic, close }

Future<void> showChatModelPrompt(BuildContext context, WidgetRef ref, ChatModelPrompt prompt) async {
  final l10n = context.l10n;
  final answer = await showDialog<_PromptAnswer>(
    context: context,
    builder: (dialog) => AlertDialog(
      key: const Key('chat-model-prompt'),
      title: Text(l10n.chatModelOverrideTitle(prompt.name)),
      content: Text(l10n.chatModelOverrideBody(
        _classLabel(context, prompt.classification),
        prompt.name,
        _classLabel(context, prompt.ceiling),
      )),
      actions: [
        for (final (value, label) in [
          (_PromptAnswer.close, l10n.chatModelDismiss),
          (_PromptAnswer.automatic, l10n.chatModelUseAutomatic),
          (_PromptAnswer.confirm, l10n.chatModelOverrideSend),
        ])
          TextButton(
            key: Key('chat-model-prompt-${value.name}'),
            onPressed: () => Navigator.of(dialog).pop(value),
            child: Text(label),
          ),
      ],
    ),
  );
  if (answer == null || answer == _PromptAnswer.close) return;

  if (answer == _PromptAnswer.automatic) {
    await ref.read(chatModelChoiceProvider(prompt.conversationId).notifier).choose(ChatModelChoice.automatic);
  }
  await ref.read(chatRepositoryProvider).retryLastFailedTurn(
        conversationId: prompt.conversationId,
        errorMessageId: prompt.messageId,
        confirmModelOverride: answer == _PromptAnswer.confirm,
      );
}
