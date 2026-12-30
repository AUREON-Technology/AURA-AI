import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../domain/task_when.dart';
import '../tasks_view_model.dart';

/// How a task's sheet closed. Null when it was put away without choosing.
enum TaskSheetResult { saved, delete }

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
  bool _titleMissing = false;
  bool _saving = false;
  bool _failed = false;

  @override
  void dispose() {
    _title.dispose();
    _note.dispose();
    super.dispose();
  }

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
    setState(() => _due = DateTime(picked.year, picked.month, picked.day, due?.hour ?? 0, due?.minute ?? 0));
  }

  Future<void> _pickTime() async {
    final due = _due;
    if (due == null) return;
    final picked = await showTimePicker(
      context: context,
      initialTime: dueHasTime(due) ? TimeOfDay.fromDateTime(due) : const TimeOfDay(hour: 9, minute: 0),
    );
    if (picked == null || !mounted) return;
    setState(() => _due = DateTime(due.year, due.month, due.day, picked.hour, picked.minute));
  }

  Future<void> _save() async {
    if (_title.text.trim().isEmpty) {
      setState(() => _titleMissing = true);
      return;
    }
    setState(() {
      _saving = true;
      _failed = false;
    });
    try {
      await ref
          .read(tasksViewModelProvider.notifier)
          .save(task: widget.task, title: _title.text, note: _note.text, due: _due);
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
    if (mounted) Navigator.of(context).pop(TaskSheetResult.saved);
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
                          : clear('task-date-clear', l10n.clearDueDate, () => setState(() => _due = null)),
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
                                () => setState(() => _due = DateTime(due.year, due.month, due.day)))
                            : null,
                        onTap: _pickTime,
                      ),
                    ],
                  ],
                ),
              ),
            ),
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
