// UX-12: a session's changed files as a folder tree, with the totals the server reported. Built
// from the same list as before (cloud: `GET .../workspace/changes`, IDE: the remote session's
// reported files); nothing is read from disk or guessed.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/engineer_file_repository.dart' show ChangedFile;

/// One folder of the tree: its name (a run of single-child folders is joined, `lib/src`), the
/// folders inside it and the files directly in it, both sorted by name.
@immutable
class ChangedFolder {
  const ChangedFolder({required this.name, required this.path, required this.folders, required this.files});

  /// Empty for the root.
  final String name;

  /// The folder's path from the root, `/`-separated; empty for the root.
  final String path;
  final List<ChangedFolder> folders;
  final List<ChangedFile> files;

  int get fileCount => files.length + folders.fold(0, (sum, f) => sum + f.fileCount);
}

/// Splits on either slash, so a Windows path from the IDE groups the same way.
List<String> _segments(String path) => path.split(RegExp(r'[\\/]+')).where((p) => p.isNotEmpty).toList();

/// The tree of [files] by folder. A file keeps its full path; only the grouping changes.
ChangedFolder buildChangedFileTree(List<ChangedFile> files) {
  final root = _MutableFolder('', '');
  for (final file in files) {
    final parts = _segments(file.path);
    var folder = root;
    for (var i = 0; i < parts.length - 1; i++) {
      final childPath = folder.path.isEmpty ? parts[i] : '${folder.path}/${parts[i]}';
      folder = folder.folders.putIfAbsent(parts[i], () => _MutableFolder(parts[i], childPath));
    }
    folder.files.add(file);
  }
  return root.freeze(isRoot: true);
}

class _MutableFolder {
  _MutableFolder(this.name, this.path);

  final String name;
  final String path;
  final folders = <String, _MutableFolder>{};
  final files = <ChangedFile>[];

  ChangedFolder freeze({bool isRoot = false}) {
    // A folder holding only one folder and no files reads as one step: `lib/src`.
    if (!isRoot && files.isEmpty && folders.length == 1) {
      final only = folders.values.single.freeze();
      return ChangedFolder(name: '$name/${only.name}', path: only.path, folders: only.folders, files: only.files);
    }
    final sortedFolders = folders.values.map((f) => f.freeze()).toList()..sort((a, b) => a.name.compareTo(b.name));
    final sortedFiles = [...files]..sort((a, b) => _baseName(a.path).compareTo(_baseName(b.path)));
    return ChangedFolder(name: name, path: path, folders: sortedFolders, files: sortedFiles);
  }
}

String _baseName(String path) {
  final parts = _segments(path);
  return parts.isEmpty ? path : parts.last;
}

/// What the files add up to: their count, and lines added and removed only where every file
/// reported them (a total over some of the files would read as the whole).
({int files, int? added, int? removed}) changedFileTotals(List<ChangedFile> files) {
  var added = 0;
  var removed = 0;
  var addedKnown = true;
  var removedKnown = true;
  for (final f in files) {
    if (f.added == null) {
      addedKnown = false;
    } else {
      added += f.added!;
    }
    if (f.removed == null) {
      removedKnown = false;
    } else {
      removed += f.removed!;
    }
  }
  return (files: files.length, added: addedKnown ? added : null, removed: addedKnown && removedKnown ? removed : null);
}

/// The changed files as a tree with a totals line, each file opening through [onOpen].
/// [fileKey] keeps each row's key what the screen used before, so a row is found the same way.
class ChangedFileTree extends StatefulWidget {
  const ChangedFileTree({
    super.key,
    required this.files,
    required this.onOpen,
    required this.fileKey,
    this.subtitle,
    this.truncated = false,
  });

  final List<ChangedFile> files;
  final ValueChanged<ChangedFile> onOpen;
  final Key Function(ChangedFile file) fileKey;

  /// A line under a file (its commit state, for a cloud session), or null.
  final String? Function(ChangedFile file)? subtitle;

  /// The server cut the list short: said under the totals.
  final bool truncated;

  @override
  State<ChangedFileTree> createState() => _ChangedFileTreeState();
}

class _ChangedFileTreeState extends State<ChangedFileTree> {
  /// Folder paths the person closed. Everything starts open, so every file shows at once.
  final _collapsed = <String>{};

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final tree = buildChangedFileTree(widget.files);
    final totals = changedFileTotals(widget.files);
    final counts = totals.added == null
        ? ''
        : totals.removed == null
            ? l10n.engineerChangeCountsUnknown(totals.added!)
            : l10n.engineerChangeCounts(totals.added!, totals.removed!);

    final rows = <Widget>[
      Padding(
        key: const Key('changed-files-totals'),
        padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, AuraSpacing.sm),
        child: Row(
          children: [
            Expanded(
              child: Text(
                l10n.engineerChangedFilesCount(totals.files),
                style: TextStyle(color: palette.textSecondary, fontWeight: FontWeight.w600),
              ),
            ),
            if (counts.isNotEmpty) Text(counts, style: AuraTypography.code(palette, color: palette.textSecondary)),
          ],
        ),
      ),
      if (widget.truncated)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
          child: Text(l10n.engineerChangedFilesCut, style: TextStyle(fontSize: 12, color: palette.warning)),
        ),
    ];
    _addFolder(context, tree, 0, rows);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: rows);
  }

  void _addFolder(BuildContext context, ChangedFolder folder, int depth, List<Widget> rows) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final indent = AuraSpacing.lg * depth;
    for (final child in folder.folders) {
      final open = !_collapsed.contains(child.path);
      rows.add(
        Semantics(
          expanded: open,
          child: InkWell(
            key: Key('changed-folder-${child.path}'),
            onTap: () => setState(() => open ? _collapsed.add(child.path) : _collapsed.remove(child.path)),
            child: Padding(
              padding: EdgeInsetsDirectional.only(start: AuraSpacing.sm + indent, top: AuraSpacing.xs, bottom: AuraSpacing.xs, end: AuraSpacing.md),
              child: Row(
                children: [
                  Icon(open ? Icons.expand_more : Icons.chevron_right, size: 18, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.xs),
                  Icon(open ? Icons.folder_open_outlined : Icons.folder_outlined, size: 18, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.sm),
                  Expanded(
                    child: Directionality(
                      // A path reads left to right whatever the app language.
                      textDirection: TextDirection.ltr,
                      child: Text(
                        child.name,
                        overflow: TextOverflow.ellipsis,
                        style: AuraTypography.code(palette, fontSize: 13),
                      ),
                    ),
                  ),
                  Text(
                    l10n.engineerChangedFilesCount(child.fileCount),
                    style: TextStyle(fontSize: 12, color: palette.textSecondary),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
      if (open) _addFolder(context, child, depth + 1, rows);
    }
    for (final file in folder.files) {
      final subtitle = widget.subtitle?.call(file);
      rows.add(
        ListTile(
          key: widget.fileKey(file),
          dense: true,
          contentPadding: EdgeInsetsDirectional.only(start: AuraSpacing.md + indent + AuraSpacing.lg, end: AuraSpacing.md),
          leading: Icon(_statusIcon(file.status), size: 18, color: palette.textSecondary),
          minLeadingWidth: 18,
          title: Directionality(
            textDirection: TextDirection.ltr,
            child: Text(_baseName(file.path), style: AuraTypography.code(palette, fontSize: 13)),
          ),
          subtitle: subtitle == null ? null : Text(subtitle),
          trailing: file.added == null
              ? null
              : Text(
                  file.removed == null
                      ? l10n.engineerChangeCountsUnknown(file.added!)
                      : l10n.engineerChangeCounts(file.added!, file.removed!),
                  style: AuraTypography.code(palette, color: palette.textSecondary, fontSize: 12),
                ),
          onTap: () => widget.onOpen(file),
        ),
      );
    }
  }

  /// The git-style status letter the server sends, where it sends one; a plain edit otherwise.
  IconData _statusIcon(String? status) => switch (status?.toUpperCase()) {
        'A' || 'ADDED' || '??' || 'UNTRACKED' => Icons.add_circle_outline,
        'D' || 'DELETED' => Icons.remove_circle_outline,
        'R' || 'RENAMED' => Icons.drive_file_rename_outline,
        _ => Icons.edit_note,
      };
}
