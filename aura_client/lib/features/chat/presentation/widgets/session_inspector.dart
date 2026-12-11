import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/agents_repository.dart';
import '../../data/chat_repository.dart';
import '../../data/chat_session_status.dart';
import '../../data/step_view_mode.dart';
import '../../data/turn_meta.dart';
import 'step_log_panel.dart';
import 'turn_status_row.dart';

/// The session details beside a wide conversation: how the chat stands, and what the server
/// reported about its newest reply (usage, steps, why it was degraded).
///
/// Everything here is read from what this device stored for that reply. Turn details are not
/// synced (only the text is), so a reply written on another device shows no usage or steps, and
/// the panel says so rather than showing zeros.
class SessionInspector extends ConsumerWidget {
  const SessionInspector({super.key, required this.conversationId});

  final String conversationId;

  static String statusLabel(AppLocalizations l10n, ChatSessionStatus status) => switch (status) {
        ChatSessionStatus.working => l10n.chatStatusWorking,
        ChatSessionStatus.needsAttention => l10n.chatStatusNeedsApproval,
        ChatSessionStatus.failed => l10n.chatStatusFailed,
        ChatSessionStatus.stopped => l10n.chatStatusStopped,
        ChatSessionStatus.completed => l10n.chatStatusCompleted,
        ChatSessionStatus.archived => l10n.chatStatusArchived,
      };

  static AuraStatusTone toneOf(ChatSessionStatus status) => switch (status) {
        ChatSessionStatus.working => AuraStatusTone.working,
        ChatSessionStatus.needsAttention => AuraStatusTone.attention,
        ChatSessionStatus.failed => AuraStatusTone.danger,
        ChatSessionStatus.stopped || ChatSessionStatus.archived => AuraStatusTone.neutral,
        ChatSessionStatus.completed => AuraStatusTone.success,
      };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final reply = ref.watch(latestAssistantRepliesProvider.select((r) => r.value?[conversationId]));
    final status = ref.watch(chatSessionStatusesProvider.select((s) => s[conversationId]));
    final streaming = ref.watch(streamingMessageIdProvider(conversationId)) != null;
    final note = TextStyle(color: palette.textSecondary, fontSize: 12, height: 1.4);

    return ListView(
      key: const ValueKey('session-inspector'),
      padding: const EdgeInsets.all(AuraSpacing.lg),
      children: [
        AuraInspectorSection(
          title: l10n.chatInspectorOverview,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (status != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                  child: AuraStatusBadge(
                    key: const ValueKey('session-inspector-status'),
                    label: statusLabel(l10n, status),
                    tone: toneOf(status),
                    pulse: status == ChatSessionStatus.working,
                  ),
                ),
              if (reply == null)
                Text(l10n.chatInspectorNoReply, style: note)
              else ...[
                if (TurnMeta.decode(reply.turnMetaJson).resolvedAgent ?? reply.agentId case final agent?)
                  AuraInspectorFact(label: l10n.chatInspectorPersona, value: personaDisplay(agent).$1),
                AuraInspectorFact(label: l10n.chatInspectorLastReply, value: _when(context, reply)),
              ],
            ],
          ),
        ),
        if (reply != null) ..._details(context, ref, reply, streaming, note),
      ],
    );
  }

  List<Widget> _details(BuildContext context, WidgetRef ref, Message reply, bool streaming, TextStyle note) {
    final l10n = context.l10n;
    final meta = TurnMeta.decode(reply.turnMetaJson);
    final usage = meta.usage;
    final degraded = meta.degraded ? TurnStatusRow.degradedNote(l10n, meta.degradedReasons) : null;
    return [
      AuraInspectorSection(
        title: l10n.chatInspectorUsage,
        child: usage == null || usage.isEmpty
            ? Text(l10n.chatInspectorNoUsage, key: const ValueKey('session-inspector-no-usage'), style: note)
            : Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (_int(usage['prompt_tokens']) case final n?)
                    AuraInspectorFact(label: l10n.chatInspectorPromptTokens, value: '$n'),
                  if (_int(usage['completion_tokens']) case final n?)
                    AuraInspectorFact(label: l10n.chatInspectorCompletionTokens, value: '$n'),
                  if (_int(usage['total_tokens']) case final n?)
                    AuraInspectorFact(label: l10n.chatInspectorTotalTokens, value: '$n'),
                  if (_num(usage['cost_usd']) case final usd?)
                    AuraInspectorFact(label: l10n.chatInspectorCost, value: l10n.usageCostValue(_usd(usd))),
                  if (usage['estimated'] == true)
                    Padding(
                      padding: const EdgeInsets.only(top: AuraSpacing.xs),
                      child: Text(l10n.chatInspectorEstimated, style: note),
                    ),
                ],
              ),
      ),
      AuraInspectorSection(
        title: l10n.chatInspectorSteps,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (degraded != null)
              Padding(
                padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                child: Text(degraded, style: note.copyWith(color: AuraPalette.of(context).warning)),
              ),
            if (StepLogPanel.dedupe(meta.steps).isEmpty)
              Text(l10n.chatInspectorNoSteps, style: note)
            else
              StepLogPanel(
                steps: meta.steps,
                live: streaming,
                mode: ref.watch(stepViewModeProvider),
                onModeChanged: ref.read(stepViewModeProvider.notifier).choose,
              ),
          ],
        ),
      ),
      Text(l10n.chatInspectorDeviceNote, style: note),
    ];
  }

  static String _when(BuildContext context, Message reply) {
    final local = (reply.updatedAt ?? reply.createdAt).toLocal();
    final m = MaterialLocalizations.of(context);
    return '${m.formatMediumDate(local)}, ${m.formatTimeOfDay(TimeOfDay.fromDateTime(local))}';
  }

  static int? _int(Object? v) => v is int ? v : (v is num ? v.round() : null);

  static double? _num(Object? v) => v is num ? v.toDouble() : null;

  static String _usd(double usd) => usd >= 1 ? usd.toStringAsFixed(2) : usd.toStringAsFixed(4);
}
