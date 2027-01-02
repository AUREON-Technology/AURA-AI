import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart' show ChatFileMode;

class TurnStatusRow extends StatelessWidget {
  final TurnMeta meta;

  /// Asks the same question again with Automatic, for an answer the picked model wrote without the
  /// person's documents. Null where it cannot (an older turn, a reply still streaming).
  final VoidCallback? onAskAutomatic;

  const TurnStatusRow({
    super.key,
    required this.meta,
    this.onAskAutomatic,
  });

  /// The person's documents were left out because the model they picked may not read them, and nothing
  /// more serious happened: said in its own words, with a way to ask again.
  static bool pickedWithoutPrivate(TurnMeta meta) =>
      meta.pickedModel != null &&
      meta.degradedReasons.contains('private_context_skipped') &&
      !meta.reasonsToExplain.any(_beforePrivate.contains);

  static const _beforePrivate = {
    'unbacked_action_claim', 'planning_failed', 'tool_failure', 'empty_generation_fallback',
    'tool_output_dropped', 'private_tools_skipped', 'chat_files_skipped',
  };

  /// The one note a degraded turn's reasons call for (audit C3), most consequential first:
  /// an answer that claimed an action, then tools that could not run, then a failed tool.
  /// `null` leaves "About this answer" in charge (fallback, taint, reduced mode).
  static String? degradedNote(AppLocalizations l10n, List<String> reasons) {
    if (reasons.contains('unbacked_action_claim')) return l10n.chatTurnNoActionTaken;
    if (reasons.contains('planning_failed')) return l10n.chatTurnToolsUnavailable;
    if (reasons.contains('tool_failure')) return l10n.chatTurnToolFailed;
    if (reasons.contains('empty_generation_fallback')) return l10n.chatTurnEmptyReply;
    if (reasons.contains('tool_output_dropped')) return l10n.chatTurnToolOutputTrimmed;
    // Tools left out says more than documents left out (the Coding Agent could not read the repository).
    if (reasons.contains('private_tools_skipped')) return l10n.chatTurnPrivateToolsSkipped;
    // ADR-082: the chat's own files are what the person attached for this very question.
    if (reasons.contains('chat_files_skipped')) return l10n.chatTurnFilesSkipped;
    if (reasons.contains('private_context_skipped')) {
      return reasons.any(_backupReasons.contains)
          ? l10n.chatTurnBackupWithoutPrivateContext
          : l10n.chatTurnPrivateContextSkipped;
    }
    if (reasons.contains('knowledge_unavailable')) return l10n.chatTurnKnowledgeUnavailable;
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // First, because it is the only note here that bears on what the
        // answer is allowed to *do* rather than on how good it is.
        // Only when something was really held for the person's OK; otherwise it is a fact about the
        // turn, in "About this answer" (2026-12-20: it stood under every answer that read a file).
        if (meta.tainted && meta.needsConfirmation)
          _Note(
            icon: Icons.gpp_maybe_outlined,
            color: palette.warning,
            text: l10n.chatTurnQuarantined,
          ),
        if (meta.interrupted)
          _Note(
            icon: Icons.stop_circle_outlined,
            color: palette.warning,
            text: l10n.chatTurnInterrupted,
          ),
        if (meta.revised)
          _Note(
            icon: Icons.shield_outlined,
            color: palette.warning,
            text: l10n.chatTurnRedacted,
          ),
        // The two outcomes of the person's own plan choice worth a line (ADR-040): Fast that the
        // server raised to planning, and a plan that was asked for and did not happen.
        if (meta.planMode?.escalated ?? false)
          _Note(
            key: const Key('turn-plan-escalated'),
            icon: Icons.checklist,
            color: palette.textSecondary,
            text: l10n.chatTurnPlanEscalated,
          )
        else if (meta.planMode?.askedForPlanButNone ?? false)
          _Note(
            key: const Key('turn-plan-unavailable'),
            icon: Icons.checklist,
            color: palette.warning,
            text: l10n.chatTurnPlanUnavailable,
          ),
        // What the run's own tool results say about the definition of done (ADR-047). Counts
        // only; the server has already put the details in the answer when something was not met.
        if (meta.acceptance case final acceptance? when acceptance.total > 0)
          _Note(
            key: const Key('turn-acceptance'),
            icon: acceptance.status == 'met' ? Icons.task_alt : Icons.rule,
            color: acceptance.status == 'unmet' ? palette.warning : palette.textSecondary,
            text: l10n.chatTurnAcceptance(
              acceptance.met,
              acceptance.total,
              acceptance.unmet,
              acceptance.unverified,
            ),
          ),
        // A file that was still being read when this was asked: asking again later brings it in.
        for (final file in meta.chatFiles.where((f) => f.reason == 'reading'))
          _Note(
            key: ValueKey('turn-chat-file-reading-${file.name}'),
            icon: Icons.hourglass_empty,
            color: palette.textSecondary,
            text: l10n.chatTurnFileReading(file.name),
          ),
        // A file that reached the answer is in "About this answer"; one that could not is a warning.
        if (_filesWithNoRoom(meta))
          _Note(
            key: const Key('turn-chat-files'),
            icon: Icons.attach_file,
            color: palette.warning,
            text: l10n.chatTurnFilesNoRoom,
          ),
        if (meta.showLowConfidence)
          _Note(
            icon: Icons.speed_outlined,
            color: palette.warning,
            text: l10n.chatTurnLowConfidence((meta.confidence! * 100).round()),
          ),
        if (pickedWithoutPrivate(meta)) ...[
          _Note(
            key: const Key('turn-picked-without-private'),
            icon: Icons.info_outline,
            color: palette.textSecondary,
            text: l10n.chatTurnPickedWithoutPrivate(meta.pickedModel!),
          ),
          if (onAskAutomatic != null)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                key: const Key('turn-ask-automatic'),
                onPressed: onAskAutomatic,
                child: Text(l10n.chatTurnAskAutomatic),
              ),
            ),
        ] else if (degradedNote(l10n, meta.reasonsToExplain) case final note?)
          _Note(
            icon: Icons.info_outline,
            color: palette.warning,
            text: note,
          ),
        // Nothing matched, or nothing was looked up: the answer stands without a line about it
        // (owner decision, 2026-12-24; it stood under every "thanks").
        if (aboutLines(l10n, meta) case final lines when lines.isNotEmpty)
          _AboutRow(lines: lines),
      ],
    );
  }

  /// Every file that has text was left out. One known only by its name, or still being read, was
  /// never going to take room.
  static bool _filesWithNoRoom(TurnMeta meta) {
    final withText = meta.chatFiles.where((f) => f.reason.isEmpty);
    return withText.isNotEmpty &&
        !meta.degradedReasons.contains('chat_files_skipped') &&
        withText.every((f) => f.mode == ChatFileMode.leftOut);
  }

  /// Reasons whose own line above already says what happened.
  static const _explained = {
    'unbacked_action_claim', 'planning_failed', 'tool_failure', 'empty_generation_fallback',
    'tool_output_dropped', 'private_tools_skipped', 'chat_files_skipped', 'private_context_skipped',
    'knowledge_unavailable', 'empty_retrieval', 'tainted_context', 'provider_fallback', 'low_confidence',
    ..._backupReasons,
  };

  /// A chat backup wrote the answer: a hosted provider standing in, or AURA's own small model.
  static const _backupReasons = {'chat_backup', 'chat_backup_small'};

  /// The facts about a turn that are worth knowing but are not warnings (2026-12-20): which of
  /// the chat's files it read, that a backup model answered, that actions wait for the person's
  /// OK, and a reduced mode with no named reason. One row under the answer opens them.
  static List<AboutLine> aboutLines(AppLocalizations l10n, TurnMeta meta) {
    final lines = <AboutLine>[];
    final read = meta.degradedReasons.contains('chat_files_skipped')
        ? const <TurnChatFile>[]
        : meta.chatFiles.where((f) => f.mode != ChatFileMode.leftOut).toList();
    if (read.isNotEmpty) {
      lines.add(AboutLine(
        icon: Icons.attach_file,
        short: l10n.chatAboutReadFilesShort(read.length),
        title: l10n.chatAboutReadFilesTitle(read.length),
        text: read.map((f) => f.mode == ChatFileMode.parts ? l10n.chatAboutFileInParts(f.name) : f.name).join(', '),
      ));
    }
    if (meta.degradedReasons.contains('provider_fallback') || meta.degradedReasons.any(_backupReasons.contains)) {
      lines.add(AboutLine(
        icon: Icons.cloud_queue,
        short: l10n.chatAboutBackupShort,
        title: l10n.chatAboutBackupTitle,
        text: l10n.chatAboutBackupText,
      ));
    }
    // Only while an action waits (owner decision 2026-12-20): every answer that read a public article
    // is tainted, and nothing about it needs an OK.
    if (meta.tainted && meta.needsConfirmation && !meta.confirmationResolved) {
      lines.add(AboutLine(
        icon: Icons.gpp_maybe_outlined,
        short: l10n.chatAboutActionsShort,
        title: l10n.chatAboutActionsTitle,
        text: l10n.chatTurnQuarantined,
      ));
    }
    final unexplained = meta.degraded &&
        degradedNote(l10n, meta.reasonsToExplain) == null &&
        !meta.searchedButEmpty &&
        meta.degradedReasons.every((r) => !_explained.contains(r));
    if (unexplained) {
      lines.add(AboutLine(
        icon: Icons.cloud_queue,
        short: l10n.chatAboutReducedShort,
        title: l10n.chatAboutReducedShort,
        text: l10n.chatTurnReducedMode,
      ));
    }
    return lines;
  }
}

/// One fact in "About this answer": a few words for the row, a title and a sentence for the sheet.
class AboutLine {
  const AboutLine({required this.icon, required this.short, required this.title, required this.text});
  final IconData icon;
  final String short;
  final String title;
  final String text;
}

class _AboutRow extends StatelessWidget {
  const _AboutRow({required this.lines});

  final List<AboutLine> lines;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final summary = lines.map((l) => l.short).join(' · ');
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.sm),
      child: Semantics(
        button: true,
        label: '${context.l10n.chatAboutTitle}: $summary',
        excludeSemantics: true,
        child: InkWell(
          key: const Key('turn-about'),
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          onTap: () => showAboutAnswer(context, lines),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs + 2),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(AuraRadius.sm),
              border: Border.all(color: palette.border),
            ),
            child: Row(
              children: [
                Icon(Icons.info_outline, size: 16, color: palette.textSecondary),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    summary,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12.5, color: palette.textSecondary),
                  ),
                ),
                Icon(
                  Directionality.of(context) == TextDirection.rtl ? Icons.chevron_left : Icons.chevron_right,
                  size: 18,
                  color: palette.textSecondary,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The sheet "About this answer" opens: each fact with a title and one sentence.
Future<void> showAboutAnswer(BuildContext context, List<AboutLine> lines) {
  final palette = AuraPalette.of(context);
  return showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    isScrollControlled: true,
    builder: (sheet) => SafeArea(
      child: Padding(
        key: const Key('turn-about-sheet'),
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              sheet.l10n.chatAboutTitle,
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600, color: palette.textPrimary),
            ),
            for (final line in lines)
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.md),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(line.icon, size: 20, color: palette.textSecondary),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(line.title,
                              style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: palette.textPrimary)),
                          const SizedBox(height: 2),
                          Text(line.text, style: TextStyle(fontSize: 13, height: 1.4, color: palette.textSecondary)),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    ),
  );
}

class _Note extends StatelessWidget {
  final IconData icon;
  final Color color;
  final String text;
  const _Note({super.key, required this.icon, required this.color, required this.text});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.sm),
      child: Row(
        children: [
          Icon(icon, size: 14, color: color),
          const SizedBox(width: 6),
          Expanded(
            child: Text(text, style: Theme.of(context).textTheme.bodySmall),
          ),
        ],
      ),
    );
  }
}
