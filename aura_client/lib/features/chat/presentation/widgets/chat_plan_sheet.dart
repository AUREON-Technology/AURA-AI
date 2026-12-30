// The plan sheet: how this conversation plans (`plan_mode`) and what "done" means for the next
// message (`success_criteria`). Opened from the composer's options menu; the choice is for this
// conversation only and is remembered on this device (core/ai/chat_plan_choice.dart).
//
// What the sheet says is limited to what the backend does (ADR-040, ADR-047): the mode decides
// whether the assistant plans, and a plan can only run tools; the definition of done is checked
// afterwards against what those tools reported -- never against the answer -- so with no tool run
// every item stays unverified.

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_plan_choice.dart';
import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';


Future<void> showChatPlanSheet(BuildContext context, String conversationId) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ChatPlanSheet(conversationId: conversationId),
  );
}

class ChatPlanSheet extends ConsumerStatefulWidget {
  const ChatPlanSheet({super.key, required this.conversationId});

  final String conversationId;

  @override
  ConsumerState<ChatPlanSheet> createState() => _ChatPlanSheetState();
}

class _ChatPlanSheetState extends ConsumerState<ChatPlanSheet> {
  final _criterion = TextEditingController();

  @override
  void dispose() {
    _criterion.dispose();
    super.dispose();
  }

  void _add() {
    final notifier = ref.read(chatPlanChoiceProvider(widget.conversationId).notifier);
    final current = ref.read(chatPlanChoiceProvider(widget.conversationId)).criteria;
    if (current.length >= kMaxCriteria) return;
    final text = _criterion.text.trim();
    if (text.isEmpty) return;
    notifier.setCriteria([...current, text]);
    _criterion.clear();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final id = widget.conversationId;
    final choice = ref.watch(chatPlanChoiceProvider(id));
    final notifier = ref.read(chatPlanChoiceProvider(id).notifier);
    final toolsOff = !ref.watch(chatSourcesChoiceProvider(id)).tools;
    final full = choice.criteria.length >= kMaxCriteria;

    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.85),
        child: ListView(
          shrinkWrap: true,
          padding: EdgeInsets.fromLTRB(
            AuraSpacing.lg,
            0,
            AuraSpacing.lg,
            AuraSpacing.lg + MediaQuery.viewInsetsOf(context).bottom,
          ),
          children: [
            Text(l10n.chatPlanSheetTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatPlanSheetIntro, style: Theme.of(context).textTheme.bodySmall),
            if (toolsOff)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.xs),
                child: Text(
                  l10n.chatPlanToolsOff,
                  key: const Key('chat-plan-tools-off'),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
            const SizedBox(height: AuraSpacing.md),
            _ModeOption(
              optionKey: const Key('chat-plan-mode-automatic'),
              selected: choice.mode == null,
              title: l10n.chatPlanModeAutomatic,
              subtitle: l10n.chatPlanModeAutomaticDesc,
              onTap: () => notifier.setMode(null),
            ),
            _ModeOption(
              optionKey: const Key('chat-plan-mode-fast'),
              selected: choice.mode == 'fast',
              title: l10n.chatPlanModeFast,
              subtitle: l10n.chatPlanModeFastDesc,
              onTap: () => notifier.setMode('fast'),
            ),
            _ModeOption(
              optionKey: const Key('chat-plan-mode-plan'),
              selected: choice.mode == 'plan',
              title: l10n.chatPlanModePlan,
              subtitle: l10n.chatPlanModePlanDesc,
              onTap: () => notifier.setMode('plan'),
            ),
            _ModeOption(
              optionKey: const Key('chat-plan-mode-review'),
              selected: choice.mode == 'review',
              title: l10n.chatPlanModeReview,
              subtitle: l10n.chatPlanModeReviewDesc,
              onTap: () => notifier.setMode('review'),
            ),
            const SizedBox(height: AuraSpacing.md),
            Text(l10n.chatPlanCriteriaTitle, style: Theme.of(context).textTheme.labelLarge),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.chatPlanCriteriaIntro, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.sm),
            for (final item in choice.criteria)
              ListTile(
                key: ValueKey('chat-plan-criterion-$item'),
                contentPadding: EdgeInsets.zero,
                dense: true,
                leading: const Icon(Icons.check_box_outline_blank, size: 20),
                title: Text(item),
                trailing: IconButton(
                  tooltip: l10n.chatPlanCriterionRemove(item),
                  icon: const Icon(Icons.close, size: 18),
                  onPressed: () => notifier.setCriteria([
                    for (final c in choice.criteria)
                      if (c != item) c,
                  ]),
                ),
              ),
            if (full)
              Text(l10n.chatPlanCriteriaFull(kMaxCriteria), style: Theme.of(context).textTheme.bodySmall)
            else
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: AuraTextField(
                      key: const Key('chat-plan-criterion-field'),
                      controller: _criterion,
                      hintText: l10n.chatPlanCriterionHint,
                      maxLength: kMaxCriterionChars,
                      textInputAction: TextInputAction.done,
                      onSubmitted: (_) => _add(),
                    ),
                  ),
                  const SizedBox(width: AuraSpacing.sm),
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: AuraButton(
                      key: const Key('chat-plan-criterion-add'),
                      label: l10n.chatPlanCriterionAdd,
                      variant: AuraButtonVariant.secondary,
                      onPressed: _add,
                    ),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _ModeOption extends StatelessWidget {
  const _ModeOption({
    required this.optionKey,
    required this.selected,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final Key optionKey;
  final bool selected;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => ListTile(
        key: optionKey,
        contentPadding: EdgeInsets.zero,
        selected: selected,
        leading: Icon(selected ? Icons.radio_button_checked : Icons.radio_button_unchecked),
        title: Text(title),
        subtitle: Text(subtitle),
        onTap: onTap,
      );
}
