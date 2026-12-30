import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/run_history_repository.dart';

/// "Stop everything", in the menu of the Code page: asks first, stops all of the person's work on the
/// server and on their computer, and says what was stopped. True when the server was asked.
Future<bool> stopEverything(BuildContext context, WidgetRef ref) async {
  final l10n = context.l10n;
  final messenger = ScaffoldMessenger.of(context);
  final palette = AuraPalette.of(context);
  final repository = ref.read(runHistoryRepositoryProvider);
  final ok = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(l10n.codeStopEverything),
      content: Text(l10n.agentStopAllMessage),
      actions: [
        TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: Text(l10n.cancel)),
        FilledButton(
          key: const ValueKey('stop-all-confirm'),
          onPressed: () => Navigator.of(ctx).pop(true),
          child: Text(l10n.agentStopAllConfirm),
        ),
      ],
    ),
  );
  if (ok != true) return false;
  try {
    final result = await repository.stopAll();
    AuraSnackbar.showOn(
      messenger,
      palette: palette,
      message: result.tasksCancelled > 0
          ? l10n.agentStopAllDoneTasks(result.turnsStopped, result.desktopSessionsClosed, result.tasksCancelled)
          : result.stoppedAnything
              ? l10n.agentStopAllDone(result.turnsStopped, result.desktopSessionsClosed)
              : result.otherWorkersSignalled
                  ? l10n.agentStopAllSignalled
                  : l10n.agentStopAllNothing,
    );
    // A task that would not cancel must not hide behind the success line.
    if (result.tasksCancelFailed > 0) {
      AuraSnackbar.showOn(
        messenger,
        palette: palette,
        message: l10n.agentStopAllTasksFailed(result.tasksCancelFailed),
        kind: AuraSnackbarKind.error,
      );
    }
  } catch (err) {
    AuraSnackbar.showOn(messenger, palette: palette, message: AuraFailure.from(err).message, kind: AuraSnackbarKind.error);
  }
  return true;
}
