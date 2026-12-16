// The chat's model chip and sheet, and the dialogs for a chosen model that cannot answer.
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
import 'package:aura_client/features/account/presentation/account_sections.dart' show routingPolicyLabel;
import 'package:aura_client/l10n/l10n.dart';

import '../../data/chat_repository.dart';

/// What the chip says for [choice]: the model's own name when it is in [models], else its id.
String chatModelChoiceLabel(BuildContext context, ChatModelChoice choice, List<CatalogModel> models) {
  final l10n = context.l10n;
  if (choice.model != null) {
    for (final m in models) {
      if (m.id == choice.model) return m.model.isEmpty ? m.id : m.model;
    }
    return choice.model!;
  }
  if (choice.routingPolicy != null) return routingPolicyLabel(context, choice.routingPolicy!);
  if (choice.requireLocal) return l10n.modelLocal;
  return l10n.chatModelAutomatic;
}

class ChatModelChip extends ConsumerWidget {
  const ChatModelChip({super.key, required this.conversationId, this.enabled = true, this.compact = false});

  final String conversationId;
  final bool enabled;

  /// Icon only: for a composer too narrow for a labelled chip (the desktop AI panel).
  final bool compact;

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
        onPressed: enabled ? () => showChatModelSheet(context, conversationId) : null,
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
        onPressed: enabled ? () => showChatModelSheet(context, conversationId) : null,
      ),
    );
  }
}

Future<void> showChatModelSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ChatModelSheet(conversationId: conversationId),
  );
}

class ChatModelSheet extends ConsumerWidget {
  const ChatModelSheet({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final choice = ref.watch(chatModelChoiceProvider(conversationId));
    final view = ref.watch(modelSettingsProvider);
    final notifier = ref.read(chatModelChoiceProvider(conversationId).notifier);

    void pick(ChatModelChoice next) => notifier.choose(next);

    final loaded = view.asData?.value;
    final models = loaded?.models ?? const <CatalogModel>[];
    final policies = loaded?.routingPolicies ?? const <String>[];

    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.85),
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          children: [
            Text(l10n.chatModelSheetTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatModelSheetIntro, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.md),
            _Option(
              optionKey: const Key('chat-model-option-automatic'),
              selected: choice.isAutomatic,
              title: l10n.chatModelAutomatic,
              subtitle: l10n.chatModelAutomaticDesc,
              onTap: () => pick(ChatModelChoice.automatic),
            ),
            if (view.hasError)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                child: Text(l10n.chatModelLoadFailed, key: const Key('chat-model-load-failed')),
              ),
            if (policies.isNotEmpty) ...[
              _Heading(l10n.chatModelSectionRouting),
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
                subtitle: loaded != null && !loaded.anyLocalModel ? Text(l10n.modelPrefsRequireLocalNone) : null,
                value: choice.model == null && choice.requireLocal,
                onChanged: loaded != null && !loaded.anyLocalModel
                    ? null
                    : (on) => pick(ChatModelChoice(routingPolicy: choice.routingPolicy, requireLocal: on)),
              ),
            ],
            if (models.isNotEmpty || choice.model != null) _Heading(l10n.chatModelSectionModels),
            if (choice.model != null && !models.any((m) => m.id == choice.model))
              _Option(
                optionKey: Key('chat-model-option-model-${choice.model}'),
                selected: true,
                title: l10n.chatModelNotListed(choice.model!),
                onTap: () {},
              ),
            for (final m in models)
              _Option(
                optionKey: Key('chat-model-option-model-${m.id}'),
                selected: choice.model == m.id,
                title: m.model.isEmpty ? m.id : m.model,
                subtitle: [
                  m.local ? l10n.modelLocal : l10n.modelThirdParty,
                  if (m.mayTrainOnPrompts) l10n.modelTrainsOnPrompts,
                  if (!m.available) l10n.modelUnavailable,
                ].join(' · '),
                onTap: () => pick(ChatModelChoice(model: m.id)),
              ),
            if (choice.model != null)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.sm),
                child: Text(l10n.chatModelPinnedNote, style: Theme.of(context).textTheme.bodySmall),
              ),
          ],
        ),
      ),
    );
  }
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.md, bottom: AuraSpacing.xs),
        child: Text(text, style: Theme.of(context).textTheme.labelLarge),
      );
}

class _Option extends StatelessWidget {
  const _Option({
    required this.optionKey,
    required this.selected,
    required this.title,
    required this.onTap,
    this.subtitle,
  });

  final Key optionKey;
  final bool selected;
  final String title;
  final String? subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => ListTile(
        key: optionKey,
        contentPadding: EdgeInsets.zero,
        selected: selected,
        leading: Icon(selected ? Icons.radio_button_checked : Icons.radio_button_unchecked),
        title: Text(title),
        subtitle: subtitle == null || subtitle!.isEmpty ? null : Text(subtitle!),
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

enum _PromptAnswer { confirm, retry, automatic, close }

Future<void> showChatModelPrompt(BuildContext context, WidgetRef ref, ChatModelPrompt prompt) async {
  final l10n = context.l10n;
  final catalog = await ref.read(modelSettingsProvider.future).then<List<CatalogModel>>(
        (v) => v.models,
        onError: (_) => const <CatalogModel>[],
      );
  if (!context.mounted) return;
  final name = catalog.where((m) => m.id == prompt.provider).map((m) => m.model).firstOrNull ?? prompt.provider;

  final String title;
  final String body;
  final List<(_PromptAnswer, String)> actions;
  if (prompt.kind == ChatModelPromptKind.overrideRequired && prompt.overrideAllowed) {
    title = l10n.chatModelOverrideTitle(name);
    body = l10n.chatModelOverrideBody(
      _classLabel(context, prompt.classification),
      name,
      _classLabel(context, prompt.ceiling),
    );
    actions = [
      (_PromptAnswer.close, l10n.chatModelDismiss),
      (_PromptAnswer.automatic, l10n.chatModelUseAutomatic),
      (_PromptAnswer.confirm, l10n.chatModelOverrideSend),
    ];
  } else if (prompt.kind == ChatModelPromptKind.overrideRequired) {
    title = l10n.chatModelOverrideRefusedTitle;
    body = l10n.chatModelOverrideRefusedBody(name);
    actions = [
      (_PromptAnswer.close, l10n.chatModelDismiss),
      (_PromptAnswer.automatic, l10n.chatModelUseAutomatic),
    ];
  } else {
    title = l10n.chatModelUnavailableTitle;
    body = l10n.chatModelUnavailableBody(name, prompt.reason ?? '');
    actions = [
      (_PromptAnswer.close, l10n.chatModelDismiss),
      (_PromptAnswer.automatic, l10n.chatModelUseAutomatic),
      (_PromptAnswer.retry, l10n.chatModelRetry),
    ];
  }

  final answer = await showDialog<_PromptAnswer>(
    context: context,
    builder: (dialog) => AlertDialog(
      key: const Key('chat-model-prompt'),
      title: Text(title),
      content: Text(body),
      actions: [
        for (final (value, label) in actions)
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
