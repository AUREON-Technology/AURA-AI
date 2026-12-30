import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';

import '../../data/chat_repository.dart';
import '../chat_view_model.dart';
import '../pending_actions_executor.dart';
import 'package:aura_client/l10n/l10n.dart';

class PendingActionsCard extends ConsumerWidget {
  const PendingActionsCard({super.key, required this.conversationId});

  /// Whose suggested actions to show, approve or reject.
  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final actions = ref.watch(pendingActionsProvider(conversationId));
    if (actions.isEmpty) return const SizedBox();
    final approving = ref.watch(chatViewModelProvider.select((s) => s.approvingActions));

    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AuraSpacing.xl,
        vertical: AuraSpacing.sm,
      ),
      child: AuraCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(Icons.auto_awesome, color: palette.success, size: 20),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(
                  child: Text(
                    context.l10n.pendingActionsTitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontWeight: FontWeight.bold,
                      fontSize: 14,
                      color: palette.textPrimary,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: AuraSpacing.md),
            ...actions.map((act) {
              final type = act['type'] ?? '';
              final params = act['params'] ?? {};
              final display = _displayFor(context.l10n, type, params, palette);
              return Padding(
                padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                child: Row(
                  children: [
                    Icon(display.icon, size: 16, color: display.color),
                    const SizedBox(width: AuraSpacing.sm),
                    Expanded(
                      child: Text(
                        display.label,
                        style: TextStyle(
                          fontSize: 13,
                          color: palette.textSecondary,
                        ),
                      ),
                    ),
                  ],
                ),
              );
            }),
            // AURA keeps a task's date but has nothing that alerts at it, so "remind me" must not read
            // as a promise.
            if (actions.any((a) => a is Map && a['type'] == 'add_task'))
              Text(
                context.l10n.pendingActionsTaskNoReminder,
                key: const Key('pending-actions-no-reminder'),
                style: TextStyle(fontSize: 12, color: palette.textSecondary),
              ),
            Divider(color: palette.border, height: 20),
            Wrap(
              alignment: WrapAlignment.end,
              spacing: AuraSpacing.sm,
              runSpacing: AuraSpacing.sm,
              children: [
                AuraButton(
                  label: context.l10n.pendingActionsReject,
                  variant: AuraButtonVariant.ghost,
                  onPressed: approving
                      ? null
                      : () => ref
                          .read(chatViewModelProvider.notifier)
                          .rejectPendingActions(conversationId: conversationId),
                ),
                AuraButton(
                  label: context.l10n.pendingActionsApprove,
                  variant: AuraButtonVariant.primary,
                  // F20: disabled with a spinner while the actions run, so a second tap cannot
                  // create them again (the view model ignores one that slips through).
                  loading: approving,
                  onPressed: () async {
                    final messenger = ScaffoldMessenger.of(context);
                    // Read before the actions run: the card is cleared once they have.
                    final savesTask = actions.any((a) => a is Map && a['type'] == 'add_task');
                    final onlyTasks = actions.every((a) => a is Map && a['type'] == 'add_task');
                    final router = GoRouter.maybeOf(context);
                    final outcome = await ref
                        .read(chatViewModelProvider.notifier)
                        .approvePendingActions(conversationId: conversationId);
                    if (outcome == null || !context.mounted) return;
                    messenger.showSnackBar(_snackBarFor(
                      outcome,
                      palette,
                      context.l10n,
                      // A saved task is on the Tasks page (owner decision F-8): say where it went.
                      viewTasks: savesTask && router != null ? () => router.go('/tasks') : null,
                      onlyTasks: onlyTasks,
                    ));
                  },
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  SnackBar _snackBarFor(
    PendingActionsOutcome outcome,
    AuraPalette palette,
    AppLocalizations l10n, {
    VoidCallback? viewTasks,
    bool onlyTasks = false,
  }) {
    if (outcome.allSucceeded) {
      return SnackBar(
        content: Text(onlyTasks ? l10n.pendingActionsTasksSaved : l10n.pendingActionsAllSucceeded),
        backgroundColor: palette.success,
        action: viewTasks == null
            ? null
            : SnackBarAction(
                key: const Key('pending-actions-view-tasks'),
                label: l10n.tasksViewTasks,
                textColor: palette.onSuccess,
                onPressed: viewTasks,
              ),
      );
    }
    if (outcome.allFailed) {
      return SnackBar(
        content: Text(l10n.pendingActionsAllFailed(outcome.failedLabels.join('; '))),
        backgroundColor: palette.danger,
      );
    }
    return SnackBar(
      content: Text(
        l10n.pendingActionsSomeFailed(outcome.failedLabels.length, outcome.failedLabels.join('; ')),
      ),
      backgroundColor: palette.warning,
    );
  }
}

class _ActionDisplay {
  final String label;
  final IconData icon;
  final Color color;
  const _ActionDisplay({
    required this.label,
    required this.icon,
    required this.color,
  });
}

_ActionDisplay _displayFor(
  AppLocalizations l10n,
  dynamic type,
  dynamic params,
  AuraPalette palette,
) {
  final t = type?.toString() ?? '';
  final p = params is Map ? params : const {};
  if (t == 'add_task') {
    return _ActionDisplay(
      label:
          l10n.chatActionCreateTaskDetail('${p['title']}', '${p['priority']}', '${p['category']}'),
      icon: Icons.playlist_add,
      color: palette.success,
    );
  }
  if (t == 'add_event') {
    return _ActionDisplay(
      label: l10n.chatActionScheduleEventAt('${p['title']}', '${p['startTime']}'),
      icon: Icons.event,
      color: palette.brand,
    );
  }
  if (t == 'add_expense') {
    return _ActionDisplay(
      label: l10n.chatActionLogExpenseFor('${p['amount']}', '${p['category']}'),
      icon: Icons.remove_circle_outline,
      color: palette.danger,
    );
  }
  if (t == 'add_income') {
    return _ActionDisplay(
      label: l10n.chatActionLogIncomeFor('${p['amount']}', '${p['category']}'),
      icon: Icons.add_circle_outline,
      color: palette.success,
    );
  }
  if (t == 'log_health') {
    final metrics = <String>[];
    if (p['waterIntakeMl'] != null) {
      metrics.add(l10n.chatHealthWater('${p['waterIntakeMl']}'));
    }
    if (p['sleepMinutes'] != null) {
      metrics.add(l10n.chatHealthSleep('${p['sleepMinutes']}'));
    }
    if (p['caloriesConsumed'] != null) {
      metrics.add('${p['caloriesConsumed']}kcal');
    }
    if (p['exerciseMinutes'] != null) {
      metrics.add(l10n.chatHealthExercise('${p['exerciseMinutes']}'));
    }
    if (p['weight'] != null) {
      metrics.add('${p['weight']}kg');
    }
    return _ActionDisplay(
      label: l10n.chatActionLogHealthDetail(metrics.join(l10n.chatListSeparator)),
      icon: Icons.favorite_outline,
      color: Colors.pinkAccent,
    );
  }
  return _ActionDisplay(
    label: pendingActionLabel(t, p),
    icon: Icons.check_circle_outline,
    color: palette.brand,
  );
}
