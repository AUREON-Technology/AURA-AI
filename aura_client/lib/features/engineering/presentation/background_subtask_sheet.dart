import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/background_subtasks_repository.dart';

/// How often the list (and an open task) is read again while something is still running.
const Duration kBackgroundSubtaskPollEvery = Duration(seconds: 5);

String backgroundSubtaskStatusLabel(AppLocalizations l10n, BackgroundSubtask task) {
  if (task.isActive && task.cancelRequested) return l10n.bgTaskStatusStopping;
  return switch (task.status) {
    'queued' => l10n.bgTaskStatusQueued,
    'running' => l10n.bgTaskStatusRunning,
    'succeeded' => l10n.bgTaskStatusSucceeded,
    'failed' => l10n.bgTaskStatusFailed,
    'cancelled' => l10n.bgTaskStatusCancelled,
    'interrupted' => l10n.bgTaskStatusInterrupted,
    _ => task.status,
  };
}

(IconData, Color) _statusLook(AuraPalette palette, BackgroundSubtask task) {
  if (task.isActive) return (Icons.autorenew, palette.warning);
  return switch (task.status) {
    'succeeded' => (Icons.check_circle_outline, palette.success),
    'cancelled' => (Icons.cancel_outlined, palette.textSecondary),
    _ => (Icons.error_outline, palette.danger),
  };
}

/// Opens [task] in a sheet. The sheet reads the task itself (`GET /agents/subtasks/{id}`), starting
/// from [task] so there is something to show at once.
Future<void> showBackgroundSubtask(BuildContext context, BackgroundSubtask task, {Duration? pollEvery}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => BackgroundSubtaskSheet(initial: task, pollEvery: pollEvery ?? kBackgroundSubtaskPollEvery),
  );
}

/// One task in full: what it was asked, its status, its answer or why it failed, and Cancel while
/// it runs. Reads the task again while it is active and the sheet is open.
class BackgroundSubtaskSheet extends ConsumerStatefulWidget {
  const BackgroundSubtaskSheet({super.key, required this.initial, this.pollEvery = kBackgroundSubtaskPollEvery});

  final BackgroundSubtask initial;
  final Duration pollEvery;

  @override
  ConsumerState<BackgroundSubtaskSheet> createState() => _BackgroundSubtaskSheetState();
}

class _BackgroundSubtaskSheetState extends ConsumerState<BackgroundSubtaskSheet> {
  Timer? _timer;
  bool _cancelling = false;

  /// The newest answer from a cancel, which is fresher than the last read.
  BackgroundSubtask? _afterCancel;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _schedule(BackgroundSubtask? task) {
    _timer?.cancel();
    if (task == null || !task.isActive) return;
    _timer = Timer(widget.pollEvery, () {
      if (!mounted) return;
      _afterCancel = null;
      ref.invalidate(backgroundSubtaskProvider(widget.initial.id));
    });
  }

  Future<void> _cancel() async {
    final l10n = context.l10n;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.bgTaskCancelTitle),
        content: Text(l10n.bgTaskCancelMessage),
        actions: [
          TextButton(onPressed: () => Navigator.of(ctx).pop(false), child: Text(l10n.bgTaskKeepRunning)),
          FilledButton(
            key: const ValueKey('bg-task-cancel-confirm'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.bgTaskCancelConfirm),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _cancelling = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      final updated = await ref.read(backgroundSubtasksRepositoryProvider).cancel(widget.initial.id);
      if (!mounted) return;
      setState(() => _afterCancel = updated);
      _schedule(updated);
      ref.invalidate(backgroundSubtasksProvider);
      messenger.showSnackBar(SnackBar(
        content: Text(updated.isActive ? l10n.bgTaskCancelRequested : l10n.bgTaskCancelled),
      ));
    } catch (err) {
      if (!mounted) return;
      messenger.showSnackBar(SnackBar(content: Text(AuraFailure.from(err).message)));
    } finally {
      if (mounted) setState(() => _cancelling = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final id = widget.initial.id;
    ref.listen(backgroundSubtaskProvider(id), (_, next) {
      if (next.hasValue) _schedule(next.value);
    });
    final read = ref.watch(backgroundSubtaskProvider(id));
    // Gone (404) once it expired: say so, but keep what was already on screen.
    final gone = read.hasValue && read.value == null;
    final task = _afterCancel ?? read.value ?? widget.initial;
    final word = backgroundSubtaskStatusLabel(l10n, task);
    final (icon, color) = _statusLook(palette, task);
    final text = Theme.of(context).textTheme;
    final fmt = DateFormat.MMMd().add_jm();

    Widget section(String title, String body, {Key? key}) => Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.md),
          child: Column(
            key: key,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(title, style: text.labelMedium?.copyWith(color: palette.textSecondary)),
              const SizedBox(height: 2),
              SelectableText(body, textDirection: directionOfText(body)),
            ],
          ),
        );

    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
        child: SingleChildScrollView(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Row(
                children: [
                  Icon(icon, size: 20, color: color),
                  const SizedBox(width: AuraSpacing.sm),
                  Expanded(child: Text(l10n.bgTaskAgent(task.agent), style: text.titleSmall)),
                  Text(word,
                      key: const ValueKey('bg-task-status'),
                      style: TextStyle(fontWeight: FontWeight.w600, color: color)),
                ],
              ),
              if (task.createdAt != null || task.finishedAt != null)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(
                    [
                      if (task.createdAt != null) l10n.bgTaskStarted(fmt.format(task.createdAt!)),
                      if (task.finishedAt != null) l10n.bgTaskEnded(fmt.format(task.finishedAt!)),
                    ].join(' · '),
                    style: TextStyle(fontSize: 12, color: palette.textSecondary),
                  ),
                ),
              if (gone)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.sm),
                  child: Text(l10n.bgTaskGone,
                      key: const ValueKey('bg-task-gone'), style: TextStyle(color: palette.textSecondary)),
                ),
              if (read.hasError && !read.hasValue)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.sm),
                  child: Text(AuraFailure.from(read.error!).message, style: TextStyle(color: palette.danger)),
                ),
              if (task.subtask.isNotEmpty) section(l10n.bgTaskRequest, task.subtask),
              if (task.result != null) section(l10n.bgTaskResult, task.result!, key: const ValueKey('bg-task-result')),
              if (task.status == 'succeeded' && task.result == null)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.md),
                  child: Text(l10n.bgTaskNoResult, style: TextStyle(color: palette.textSecondary)),
                ),
              if (task.error != null && task.status != 'cancelled')
                section(l10n.bgTaskError, task.error!, key: const ValueKey('bg-task-error')),
              if (task.isActive && !gone) ...[
                const SizedBox(height: AuraSpacing.lg),
                if (task.cancelRequested)
                  Text(l10n.bgTaskCancelRequested,
                      key: const ValueKey('bg-task-stopping'), style: TextStyle(color: palette.textSecondary))
                else
                  AuraButton(
                    key: const ValueKey('bg-task-cancel'),
                    label: l10n.bgTaskCancel,
                    icon: Icons.stop_circle_outlined,
                    variant: AuraButtonVariant.destructive,
                    expand: true,
                    loading: _cancelling,
                    onPressed: _cancel,
                  ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
