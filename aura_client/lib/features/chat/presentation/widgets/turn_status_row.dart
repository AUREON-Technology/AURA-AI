import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'chat_files_widgets.dart' show chatFilesNote;

class TurnStatusRow extends StatelessWidget {
  final TurnMeta meta;
  final bool hasCitations;

  const TurnStatusRow({
    super.key,
    required this.meta,
    required this.hasCitations,
  });

  /// The one note a degraded turn's reasons call for (audit C3), most consequential first:
  /// an answer that claimed an action, then tools that could not run, then a failed tool.
  /// `null` leaves the generic notes below in charge (fallback, taint, empty library).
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
    if (reasons.contains('private_context_skipped')) return l10n.chatTurnPrivateContextSkipped;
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
        if (meta.tainted)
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
        if (chatFilesNote(l10n, meta) case final note?)
          _Note(
            key: const Key('turn-chat-files'),
            icon: Icons.attach_file,
            color: palette.textSecondary,
            text: note,
          ),
        if (meta.showLowConfidence)
          _Note(
            icon: Icons.speed_outlined,
            color: palette.warning,
            text: l10n.chatTurnLowConfidence((meta.confidence! * 100).round()),
          ),
        if (degradedNote(l10n, meta.degradedReasons) case final note?)
          _Note(
            icon: Icons.info_outline,
            color: palette.warning,
            text: note,
          )
        else if (meta.degraded && meta.searchedButEmpty)
          _Note(
            icon: Icons.link_off,
            color: palette.textSecondary,
            text: l10n.chatTurnLibraryEmpty,
          )
        else if (meta.degraded)
          _Note(
            icon: Icons.cloud_queue,
            color: palette.textSecondary,
            text: l10n.chatTurnReducedMode,
          )
        else if (!hasCitations)
          _Note(
            icon: Icons.link_off,
            color: palette.textSecondary,
            text: meta.searchedButEmpty ? l10n.chatTurnLibraryEmpty : l10n.chatTurnUngrounded,
          ),
      ],
    );
  }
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
