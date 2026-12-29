import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../data/turn_meta.dart';
import 'sandbox_diff_view.dart';
import 'step_log_panel.dart';
import 'step_messages.dart' show addedCount, removedCount, showStepChangeSheet;

/// One file the reply changed: its path, its line counts over every step that touched it, whether
/// the reply created it, and the diffs of those steps in order.
class ChangedFile {
  const ChangedFile({required this.path, this.added = 0, this.removed = 0, this.isNew = false, this.diffs = const []});

  final String path;
  final int added;
  final int removed;
  final bool isNew;
  final List<String> diffs;
}

const _fileTools = {'write_file', 'write_files', 'edit_file'};

/// The files a reply's finished file steps changed, in the order each was first touched.
///
/// A file is new when the first step that touched it wrote it whole and removed nothing, or its
/// diff starts from an empty file (`@@ -0,0`).
List<ChangedFile> changedFiles(List<TurnStep> steps) {
  final byPath = <String, ChangedFile>{};
  for (final s in StepLogPanel.dedupe(steps)) {
    // What a helper agent wrote stays in the project also when its part failed or was stopped.
    final part = s.part != null;
    if (!part && !_fileTools.contains(s.tool)) continue;
    if (!part && s.status != 'succeeded' && s.status != 'done') continue;
    final path = s.path?.trim() ?? '';
    final touched = s.changes.isNotEmpty
        ? s.changes
        : [
            if (path.isNotEmpty)
              StepFileChange(path: path, added: s.added ?? 0, removed: s.removed ?? 0, diff: s.diff),
          ];
    for (final change in touched) {
      final before = byPath[change.path];
      final diff = change.diff;
      final createdHere =
          (!part && s.tool != 'edit_file' && change.removed == 0) || (diff != null && diff.contains('@@ -0,0 '));
      byPath[change.path] = ChangedFile(
        path: change.path,
        added: (before?.added ?? 0) + change.added,
        removed: (before?.removed ?? 0) + change.removed,
        isNew: before?.isNew ?? createdHere,
        diffs: [...?before?.diffs, ?diff],
      );
    }
  }
  return byPath.values.toList();
}

/// After the Engineer's work, a short summary of what it changed: each file with a New badge where
/// it was created and its added and removed lines, the totals, and a button that opens every
/// change. Tapping a file opens its own change. Shows nothing when no file changed.
class FilesChangedCard extends StatelessWidget {
  const FilesChangedCard({super.key, required this.steps});

  final List<TurnStep> steps;

  @override
  Widget build(BuildContext context) {
    final files = changedFiles(steps);
    if (files.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final code = AuraTypography.code(palette, fontSize: 12);
    final added = files.fold<int>(0, (t, f) => t + f.added);
    final removed = files.fold<int>(0, (t, f) => t + f.removed);
    final allDiffs = [for (final f in files) ...f.diffs];

    Widget counts(int a, int r) => Directionality(
          textDirection: TextDirection.ltr,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (a > 0) Text(addedCount(a), style: code.copyWith(color: palette.success)),
              if (a > 0 && r > 0) const SizedBox(width: AuraSpacing.xs),
              if (r > 0) Text(removedCount(r), style: code.copyWith(color: palette.danger)),
            ],
          ),
        );

    return Container(
      key: const Key('files-changed-card'),
      width: double.infinity,
      margin: const EdgeInsets.only(top: AuraSpacing.sm),
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Icon(Icons.difference_outlined, size: 16, color: palette.textSecondary),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  l10n.chatFilesChangedCount(files.length),
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: palette.textPrimary),
                ),
              ),
              counts(added, removed),
            ],
          ),
          const SizedBox(height: AuraSpacing.xs),
          for (final f in files)
            InkWell(
              key: Key('files-changed-row-${f.path}'),
              borderRadius: BorderRadius.circular(AuraRadius.sm),
              onTap: f.diffs.isEmpty ? null : () => showStepChangeSheet(context, path: f.path, diff: f.diffs.join('\n')),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
                child: Row(
                  children: [
                    // A path is Latin text: it reads left to right in Arabic too.
                    Expanded(
                      child: Text(
                        f.path,
                        textDirection: TextDirection.ltr,
                        textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.end : TextAlign.start,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: code.copyWith(color: palette.textPrimary),
                      ),
                    ),
                    if (f.isNew) ...[
                      const SizedBox(width: AuraSpacing.sm),
                      Container(
                        key: Key('files-changed-new-${f.path}'),
                        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.xs + 2, vertical: 1),
                        decoration: BoxDecoration(
                          color: palette.success.withValues(alpha: 0.14),
                          borderRadius: BorderRadius.circular(AuraRadius.sm),
                        ),
                        child: Text(l10n.chatFileNew, style: TextStyle(fontSize: 11, color: palette.success)),
                      ),
                    ],
                    const SizedBox(width: AuraSpacing.sm),
                    counts(f.added, f.removed),
                  ],
                ),
              ),
            ),
          if (allDiffs.isNotEmpty)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton(
                key: const Key('files-changed-open'),
                style: TextButton.styleFrom(
                  padding: EdgeInsets.zero,
                  minimumSize: const Size(0, 32),
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                onPressed: () => showAllChanges(context, files),
                child: Text(l10n.chatOpenChanges),
              ),
            ),
        ],
      ),
    );
  }
}

/// Every file's change, one after the other, in one sheet.
Future<void> showAllChanges(BuildContext context, List<ChangedFile> files) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (context) {
      final palette = AuraPalette.of(context);
      return SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
          child: SingleChildScrollView(
            key: const Key('files-changed-sheet'),
            padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final f in files)
                  if (f.diffs.isNotEmpty) ...[
                    Text(
                      f.path,
                      textDirection: TextDirection.ltr,
                      style: AuraTypography.code(palette, fontSize: 13).copyWith(color: palette.textPrimary),
                    ),
                    const SizedBox(height: AuraSpacing.sm),
                    SandboxDiffView(diffText: f.diffs.join('\n'), lineNumbers: true),
                    const SizedBox(height: AuraSpacing.lg),
                  ],
              ],
            ),
          ),
        ),
      );
    },
  );
}
