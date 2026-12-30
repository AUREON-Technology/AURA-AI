import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/core/notifications/push_token_source.dart' show PushPermission;
import 'package:aura_client/l10n/l10n.dart';

import '../../domain/task_repeat.dart';
import '../../domain/task_when.dart';
import '../tasks_view_model.dart';

/// How a task's sheet closed. Null when it was put away without choosing. [savedAlertsOff]: saved with
/// a reminder that cannot arrive, because the phone's settings refuse AURA's alerts.
enum TaskSheetResult { saved, savedAlertsOff, delete }

/// The sheet that makes a task, or, with [task], changes it. Deleting is left to the page, whose
/// Undo outlives the sheet.
Future<TaskSheetResult?> showTaskSheet(BuildContext context, {Task? task}) => showModalBottomSheet<TaskSheetResult>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      constraints: const BoxConstraints(maxWidth: 560),
      builder: (_) => TaskSheet(task: task),
    );

class TaskSheet extends ConsumerStatefulWidget {
  const TaskSheet({super.key, this.task});

  final Task? task;

  @override
  ConsumerState<TaskSheet> createState() => _TaskSheetState();
}

class _TaskSheetState extends ConsumerState<TaskSheet> {
  late final _title = TextEditingController(text: widget.task?.title);
  late final _note = TextEditingController(text: widget.task?.description);
  late DateTime? _due = widget.task?.dueDate?.toLocal();
  late bool _remind = widget.task != null && hasReminder(widget.task!, DateTime.now());
  late TaskRepeat _repeat = TaskRepeat.of(widget.task?.repeatRule);

  /// How long before the task's time it alerts. Only a chat can ask for one that is not zero ("remind
  /// me an hour before"); it stays when the day or the time changes here.
  late Duration _early = _remind ? _due?.difference(widget.task!.remindAt!) ?? Duration.zero : Duration.zero;
  bool _reminderPassed = false;
  bool _titleMissing = false;
  bool _saving = false;
  bool _failed = false;

  @override
  void dispose() {
    _title.dispose();
    _note.dispose();
    super.dispose();
  }

  void _setDue(DateTime? due) => setState(() {
        _due = due;
        _reminderPassed = false;
        if (due == null) _repeat = TaskRepeat.never;
        // A reminder needs a time to come at.
        if (due == null || !dueHasTime(due)) _remind = false;
      });

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final due = _due;
    final picked = await showDatePicker(
      context: context,
      initialDate: due ?? now,
      // A task that is already late can still be opened on its own day.
      firstDate: due != null && due.isBefore(now) ? due : now,
      lastDate: due != null && due.year > now.year + 5 ? due : DateTime(now.year + 5, 12, 31),
    );
    if (picked == null || !mounted) return;
    // The time chosen before stays.
    _setDue(DateTime(picked.year, picked.month, picked.day, due?.hour ?? 0, due?.minute ?? 0));
  }

  Future<void> _pickTime() async {
    final due = _due;
    if (due == null) return;
    final picked = await showTimePicker(
      context: context,
      initialTime: dueHasTime(due) ? TimeOfDay.fromDateTime(due) : const TimeOfDay(hour: 9, minute: 0),
    );
    if (picked == null || !mounted) return;
    _setDue(DateTime(due.year, due.month, due.day, picked.hour, picked.minute));
  }

  /// Asks for the day and the time first when the task has none: that is when the alert comes.
  Future<void> _setRemind(bool on) async {
    if (on) {
      if (_due == null) await _pickDate();
      if (!mounted || _due == null) return;
      if (!dueHasTime(_due!)) await _pickTime();
      if (!mounted || !dueHasTime(_due!)) return;
    }
    setState(() {
      _remind = on;
      _early = Duration.zero;
      _reminderPassed = false;
    });
  }

  Future<void> _pickRepeat() async {
    final picked = await showModalBottomSheet<TaskRepeat>(
      context: context,
      showDragHandle: true,
      constraints: const BoxConstraints(maxWidth: 560),
      builder: (context) => SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final repeat in TaskRepeat.values)
                ListTile(
                  key: ValueKey('task-repeat-${repeat.name}'),
                  title: Text(_repeatLabel(context.l10n, repeat)),
                  selected: repeat == _repeat,
                  trailing: repeat == _repeat ? const Icon(Icons.check) : null,
                  onTap: () => Navigator.of(context).pop(repeat),
                ),
            ],
          ),
        ),
      ),
    );
    if (picked == null || !mounted) return;
    // It comes round from a day, so it needs one.
    if (picked != TaskRepeat.never && _due == null) await _pickDate();
    if (!mounted || (picked != TaskRepeat.never && _due == null)) return;
    setState(() {
      _repeat = picked;
      _reminderPassed = false;
    });
  }

  static String _repeatLabel(AppLocalizations l10n, TaskRepeat repeat) => switch (repeat) {
        TaskRepeat.never => l10n.tasksRepeatNever,
        TaskRepeat.daily => l10n.tasksRepeatDaily,
        TaskRepeat.weekly => l10n.tasksRepeatWeekly,
        TaskRepeat.monthly => l10n.tasksRepeatMonthly,
      };

  Future<void> _save() async {
    if (_title.text.trim().isEmpty) {
      setState(() => _titleMissing = true);
      return;
    }
    var remindAt = _remind ? _due?.subtract(_early) : null;
    if (remindAt != null && !remindAt.isAfter(DateTime.now())) {
      remindAt = nextOccurrence(remindAt, _repeat, after: DateTime.now());
      if (remindAt == null) {
        setState(() => _reminderPassed = true);
        return;
      }
    }
    setState(() {
      _saving = true;
      _failed = false;
    });
    try {
      await ref
          .read(tasksViewModelProvider.notifier)
          .save(
              task: widget.task, title: _title.text, note: _note.text, due: _due, remindAt: remindAt, repeat: _repeat);
    } catch (_) {
      // What was typed stays in the sheet.
      if (mounted) {
        setState(() {
          _saving = false;
          _failed = true;
        });
      }
      return;
    }
    // Asked the first time a reminder is set, which is when the reason for alerts is plain.
    final alertsOff =
        remindAt != null && await ref.read(pushRegistrarProvider).enable() == PushPermission.denied;
    if (mounted) Navigator.of(context).pop(alertsOff ? TaskSheetResult.savedAlertsOff : TaskSheetResult.saved);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final locale = Localizations.localeOf(context).toLanguageTag();
    final due = _due;
    final timed = due != null && dueHasTime(due);
    Widget clear(String key, String tooltip, VoidCallback onPressed) => IconButton(
          key: ValueKey(key),
          tooltip: tooltip,
          icon: const Icon(Icons.close, size: 20),
          onPressed: onPressed,
        );
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
        child: ListView(
          key: const ValueKey('task-sheet'),
          shrinkWrap: true,
          padding: EdgeInsets.fromLTRB(
              AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg + MediaQuery.viewInsetsOf(context).bottom),
          children: [
            Text(widget.task == null ? l10n.tasksNew : l10n.tasksEdit, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.lg),
            AuraTextField(
              key: const ValueKey('task-title'),
              controller: _title,
              label: l10n.tasksTitleHint,
              maxLength: 200,
              autofocus: widget.task == null,
              errorText: _titleMissing ? l10n.tasksTitleRequired : null,
              textInputAction: TextInputAction.done,
              onChanged: (_) {
                if (_titleMissing) setState(() => _titleMissing = false);
              },
            ),
            const SizedBox(height: AuraSpacing.md),
            AuraTextField(
              key: const ValueKey('task-note'),
              controller: _note,
              label: l10n.tasksNoteLabel,
              maxLines: 3,
            ),
            const SizedBox(height: AuraSpacing.md),
            AuraCard(
              padding: EdgeInsets.zero,
              child: AuraListTileStyle(
                child: Column(
                  children: [
                    AuraListTile(
                      key: const ValueKey('task-date'),
                      icon: Icons.event_outlined,
                      title: l10n.tasksDueDate,
                      subtitle: due == null ? l10n.tasksNoDueDate : DateFormat.yMMMEd(locale).format(due),
                      trailing: due == null
                          ? null
                          : clear('task-date-clear', l10n.clearDueDate, () => _setDue(null)),
                      onTap: _pickDate,
                    ),
                    if (due != null) ...[
                      Divider(height: 1, color: palette.border),
                      AuraListTile(
                        key: const ValueKey('task-time'),
                        icon: Icons.schedule,
                        title: l10n.tasksDueTime,
                        subtitle: timed ? DateFormat.jm(locale).format(due) : l10n.tasksAnyTime,
                        trailing: timed
                            ? clear('task-time-clear', l10n.tasksClearTime,
                                () => _setDue(DateTime(due.year, due.month, due.day)))
                            : null,
                        onTap: _pickTime,
                      ),
                    ],
                    Divider(height: 1, color: palette.border),
                    AuraListTile(
                      key: const ValueKey('task-remind'),
                      icon: Icons.notifications_outlined,
                      title: l10n.tasksRemind,
                      subtitle: _remind && _early != Duration.zero && due != null
                          ? l10n.tasksRemindAt(DateFormat.MMMEd(locale).add_jm().format(due.subtract(_early)))
                          : l10n.tasksRemindHelp,
                      trailing:
                          Switch(key: const ValueKey('task-remind-switch'), value: _remind, onChanged: _setRemind),
                      onTap: () => _setRemind(!_remind),
                    ),
                    Divider(height: 1, color: palette.border),
                    AuraListTile(
                      key: const ValueKey('task-repeat'),
                      icon: Icons.repeat,
                      title: l10n.tasksRepeat,
                      subtitle: _repeatLabel(l10n, _repeat),
                      onTap: _pickRepeat,
                    ),
                  ],
                ),
              ),
            ),
            if (_reminderPassed) ...[
              const SizedBox(height: AuraSpacing.md),
              Text(
                l10n.tasksRemindPassed,
                key: const ValueKey('task-remind-passed'),
                style: TextStyle(color: palette.danger),
              ),
            ],
            if (_failed) ...[
              const SizedBox(height: AuraSpacing.md),
              Text(
                l10n.tasksSaveFailed,
                key: const ValueKey('task-save-failed'),
                style: TextStyle(color: palette.danger),
              ),
            ],
            const SizedBox(height: AuraSpacing.lg),
            Row(
              children: [
                if (widget.task != null) ...[
                  Expanded(
                    child: AuraButton(
                      key: const ValueKey('task-delete'),
                      label: l10n.commonDelete,
                      variant: AuraButtonVariant.destructive,
                      onPressed: _saving ? null : () => Navigator.of(context).pop(TaskSheetResult.delete),
                    ),
                  ),
                  const SizedBox(width: AuraSpacing.md),
                ],
                Expanded(
                  child: AuraButton(
                    key: const ValueKey('task-save'),
                    label: l10n.commonSave,
                    loading: _saving,
                    onPressed: _saving ? null : _save,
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
