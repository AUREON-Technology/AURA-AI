// One turn of a Code session as the screen shows it: the person's message as a flat rounded bubble,
// and the reply as formatted text on the page with its steps, what was added while it worked, what
// went wrong, and the result card. Shared by the cloud session page and the page that follows a
// desktop session, so the same work reads the same wherever it ran.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/features/chat/data/step_view_mode.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart' show AnswerMarkdown;
import 'package:aura_client/features/chat/presentation/widgets/step_log_panel.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'agents_card.dart';
import 'turn_result_card.dart';

/// What the person sent.
class CodeMessageBubble extends StatelessWidget {
  const CodeMessageBubble({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Align(
      alignment: AlignmentDirectional.centerEnd,
      child: Container(
        margin: const EdgeInsetsDirectional.only(top: AuraSpacing.xs, bottom: AuraSpacing.xs, start: AuraSpacing.xxl),
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.md),
        decoration: BoxDecoration(
          gradient: palette.userBubbleGradient,
          borderRadius: BorderRadius.circular(AuraRadius.xl),
        ),
        child: Text(
          text,
          textDirection: directionOfText(text),
          style: Theme.of(context).textTheme.bodyLarge?.copyWith(color: palette.onUserBubble),
        ),
      ),
    );
  }
}

/// A reply's text, formatted (headings, lists, code) and in its own direction.
class CodeReplyText extends StatelessWidget {
  const CodeReplyText({super.key, required this.text, this.streaming = false});

  final String text;
  final bool streaming;

  @override
  Widget build(BuildContext context) => Directionality(
        textDirection: directionOfText(text) ?? Directionality.of(context),
        child: AnswerMarkdown(data: text, streaming: streaming),
      );
}

/// What the person added while the turn worked, under the reply that took it in.
class SteeredNotes extends StatelessWidget {
  const SteeredNotes({super.key, required this.texts});

  final List<String> texts;

  @override
  Widget build(BuildContext context) {
    if (texts.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    return Column(
      key: const Key('steered-notes'),
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final text in texts)
          Container(
            margin: const EdgeInsets.only(top: AuraSpacing.sm),
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
            decoration: BoxDecoration(
              color: palette.surfaceVariant,
              borderRadius: BorderRadius.circular(AuraRadius.md),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  context.l10n.codeSteered,
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: palette.textSecondary),
                ),
                Text(text, textDirection: directionOfText(text), style: TextStyle(color: palette.textPrimary)),
              ],
            ),
          ),
      ],
    );
  }
}

class CodeReplyView extends ConsumerWidget {
  const CodeReplyView({
    super.key,
    required this.text,
    this.steps = const [],
    this.live = false,
    this.error,
    this.note,
    this.steered = const [],
    this.onReview,
    this.onDraftPullRequest,
    this.onStopPart,
    this.awaitingApproval = true,
    this.approved = false,
  });

  final String text;

  /// Whether the steps held for the person's OK can still get it, and whether they did.
  final bool awaitingApproval;
  final bool approved;

  /// The turn's own steps, and the parts of it that other agents do ([AgentsCard]).
  final List<TurnStep> steps;

  /// The turn is still running: only then can a step be running, and there is no result yet.
  final bool live;

  /// What the server said went wrong, kept apart from the answer.
  final String? error;

  /// How a finished turn ended when its text does not say it (stopped, no answer).
  final String? note;
  final List<String> steered;
  final VoidCallback? onReview;
  final VoidCallback? onDraftPullRequest;
  final Future<void> Function(String stepId)? onStopPart;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final mode = ref.watch(stepViewModeProvider);
    final parts = agentPartsOf(steps);
    final own = parts.isEmpty ? steps : [for (final s in steps) if (s.part == null) s];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (text.isNotEmpty) CodeReplyText(text: text, streaming: live),
        // Nothing has come yet: say that it works rather than leave the page still.
        if (live && text.isEmpty && parts.isEmpty && StepLogPanel.rowsFor(own, mode).isEmpty)
          Text(
            context.l10n.codeWorking,
            key: const ValueKey('code-working'),
            style: TextStyle(color: palette.textSecondary),
          ),
        AgentsCard(steps: steps, live: live, onStopPart: onStopPart),
        if (StepLogPanel.rowsFor(own, mode).isNotEmpty)
          Padding(
            padding: EdgeInsets.only(top: text.isEmpty && parts.isEmpty ? 0 : AuraSpacing.md),
            child: StepLogPanel(
              key: const ValueKey('cloud-reply-steps'),
              steps: own,
              live: live,
              showCount: true,
              plain: true,
              awaitingApproval: awaitingApproval,
              approved: approved,
              mode: mode,
              onModeChanged: ref.read(stepViewModeProvider.notifier).choose,
            ),
          ),
        SteeredNotes(texts: steered),
        if (error != null)
          Padding(
            padding: EdgeInsets.only(top: text.isEmpty ? 0 : AuraSpacing.xs),
            child: Row(
              key: const ValueKey('cloud-reply-error'),
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.error_outline, size: 16, color: palette.danger),
                const SizedBox(width: AuraSpacing.xs),
                Flexible(
                  child: Text(error!, textDirection: directionOfText(error!), style: TextStyle(color: palette.danger)),
                ),
              ],
            ),
          ),
        if (note != null && error == null)
          Padding(
            padding: const EdgeInsets.only(top: AuraSpacing.xs),
            child: Text(
              note!,
              key: const ValueKey('code-reply-note'),
              style: TextStyle(fontSize: 13, color: palette.textSecondary),
            ),
          ),
        if (!live) TurnResultCard.ofSteps(steps, onReview: onReview, onDraftPullRequest: onDraftPullRequest),
      ],
    );
  }
}
