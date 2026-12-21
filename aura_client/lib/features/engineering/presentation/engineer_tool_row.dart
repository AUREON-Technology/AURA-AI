// One step the Engineer took on a file, as a row (the navy design's tool rows, phone spec 6.3):
// an icon, a verb ("Read", "Edited"), the file's name in a code chip, and the green +A and red −R
// line counts at the end when they are known. Tapping it opens the file view where there is one.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/tool_chips.dart';
import 'package:aura_client/features/chat/presentation/widgets/tool_call_state.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What kind of step a row shows: picks its icon and verb.
enum EngineerToolKind { read, edited, created, ran, listed, searched, background, other }

class EngineerToolRow extends StatelessWidget {
  const EngineerToolRow({
    super.key,
    required this.kind,
    this.label,
    this.path,
    this.added,
    this.removed,
    this.onTap,
    this.active = false,
    this.state,
    this.errorKind,
  });

  /// A chat tool call (`{name, arguments?, settled?}`) as a row: its verb from the tool's name, and
  /// the file from its `path` (or `file_path`) argument when it names one. [label] is what a tool
  /// with no verb of its own is called.
  factory EngineerToolRow.fromToolCall(
    Map<String, dynamic> call, {
    Key? key,
    required String label,
    VoidCallback? onTap,
    bool live = false,
  }) {
    final name = (call['name'] as String?) ?? '';
    final args = call['arguments'];
    String? path;
    if (args is Map) {
      for (final field in const ['path', 'file_path', 'file', 'filename']) {
        final value = args[field];
        if (value is String && value.trim().isNotEmpty) {
          path = value.trim();
          break;
        }
      }
    }
    int? count(Object? v) => v is int ? v : (v is num ? v.toInt() : null);
    final state = toolCallState(call, live: live);
    return EngineerToolRow(
      key: key,
      kind: kindFor(name),
      label: label,
      path: path,
      added: count(call['added']),
      removed: count(call['removed']),
      active: state == ToolCallState.running,
      state: state,
      errorKind: call['error_kind'],
      onTap: onTap,
    );
  }

  /// The kind a tool's name means. Anything else is [EngineerToolKind.other], shown by its label.
  static EngineerToolKind kindFor(String tool) => switch (tool) {
    'read_file' || 'read_files' || 'view_file' || 'open_file' => EngineerToolKind.read,
    'edit_file' || 'apply_patch' || 'write_files' || 'replace_in_file' => EngineerToolKind.edited,
    'write_file' || 'create_file' => EngineerToolKind.created,
    'run_command' || 'run_tests' || 'shell' => EngineerToolKind.ran,
    'list_files' || 'list_directory' => EngineerToolKind.listed,
    'search_files' || 'grep' || 'search_code' || 'search_knowledge' => EngineerToolKind.searched,
    'start_background_command' ||
    'read_background_output' ||
    'list_background_commands' ||
    'stop_background_command' => EngineerToolKind.background,
    _ => EngineerToolKind.other,
  };

  final EngineerToolKind kind;

  /// The words for [EngineerToolKind.other] and [EngineerToolKind.background]; ignored for the
  /// kinds that have a verb.
  final String? label;

  /// The file the step was on; its last segment is shown, the whole path on long-press.
  final String? path;

  /// Lines added and removed, where known. Unknown is not zero: an unknown count is not shown.
  final int? added;
  final int? removed;

  /// Opens the file view. Null where there is no file view for this step.
  final VoidCallback? onTap;

  /// Still running: the row's border takes the accent.
  final bool active;

  /// What became of the call (UX-TL-01), and why if it was refused. Null where the row stands for
  /// something done, with no outcome to tell.
  final ToolCallState? state;
  final Object? errorKind;

  static String _baseName(String path) {
    final parts = path.split(RegExp(r'[\\/]+')).where((p) => p.isNotEmpty).toList();
    return parts.isEmpty ? path : parts.last;
  }

  String _verb(AppLocalizations l10n) => switch (kind) {
    EngineerToolKind.read => l10n.codeToolRead,
    EngineerToolKind.edited => l10n.codeToolEdited,
    EngineerToolKind.created => l10n.codeToolCreated,
    EngineerToolKind.ran => l10n.codeToolRan,
    EngineerToolKind.listed => l10n.codeToolListed,
    EngineerToolKind.searched => l10n.codeToolSearched,
    EngineerToolKind.background || EngineerToolKind.other => label ?? '',
  };

  IconData get _icon => switch (kind) {
    EngineerToolKind.read => Icons.description_outlined,
    EngineerToolKind.edited => Icons.edit_outlined,
    EngineerToolKind.created => Icons.note_add_outlined,
    EngineerToolKind.ran => Icons.terminal,
    EngineerToolKind.listed => Icons.folder_outlined,
    EngineerToolKind.searched => Icons.search,
    EngineerToolKind.background => Icons.play_circle_outline,
    EngineerToolKind.other => Icons.build_outlined,
  };

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final state = this.state;
    // Only a finished call is told in the past tense ("Ran"): a running, refused or failed one
    // names the tool, so it never reads as one that happened.
    final told = state == null || state == ToolCallState.done;
    final verb = told ? _verb(l10n) : (label ?? _verb(l10n));
    final word = state == null ? null : toolStateWord(l10n, state);
    final reason = toolRefusalReason(context, state, errorKind);
    final file = path == null ? null : _baseName(path!);
    final countsLabel = added == null
        ? null
        : removed == null
        ? l10n.codeToolAddedLabel(added!)
        : l10n.codeToolCountsLabel(added!, removed!);
    final chipStyle = AuraTypography.code(palette, color: palette.brandOnSurfaceText, fontSize: 13).copyWith(
      decoration: onTap == null ? null : TextDecoration.underline,
      decorationColor: palette.brandOnSurfaceText,
    );
    final counts = AuraTypography.code(palette, fontSize: 13);
    final addedText = '+$added';
    final removedText = '−$removed';

    final row = Container(
      constraints: const BoxConstraints(minHeight: 48),
      padding: const EdgeInsetsDirectional.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: active ? palette.brand : toolStateBorder(palette, state)),
      ),
      child: Row(
        children: [
          Icon(_icon, size: 18, color: palette.textSecondary),
          const SizedBox(width: AuraSpacing.md),
          if (file == null)
            Expanded(child: Text(verb, style: text.bodyMedium?.copyWith(color: palette.textPrimary)))
          else ...[
            Text(verb, style: text.bodyMedium?.copyWith(color: palette.textPrimary)),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: Tooltip(
                  message: path!,
                  child: Container(
                    key: const Key('engineer-tool-file'),
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
                    decoration: BoxDecoration(
                      color: palette.surfaceVariant,
                      borderRadius: BorderRadius.circular(AuraRadius.sm),
                    ),
                    // A file name reads left to right whatever the app language.
                    child: Text(
                      file,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      textDirection: TextDirection.ltr,
                      style: chipStyle,
                    ),
                  ),
                ),
              ),
            ),
          ],
          if (added != null) ...[
            const SizedBox(width: AuraSpacing.sm),
            ExcludeSemantics(
              child: Text(
                addedText,
                key: const Key('engineer-tool-added'),
                style: counts.copyWith(color: palette.success),
              ),
            ),
            if (removed != null) ...[
              const SizedBox(width: AuraSpacing.sm),
              ExcludeSemantics(
                child: Text(
                  removedText,
                  key: const Key('engineer-tool-removed'),
                  style: counts.copyWith(color: palette.danger),
                ),
              ),
            ],
          ],
          if (state != null) ...[
            const SizedBox(width: AuraSpacing.sm),
            ToolStateMark(state: state, size: 16),
            const SizedBox(width: AuraSpacing.xs),
            Text(word!, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
          ],
        ],
      ),
    );

    Widget body = Semantics(
      button: onTap != null,
      label: [verb, ?file, ?countsLabel, ?word?.toLowerCase()].join(', '),
      excludeSemantics: true,
      child: onTap == null
          ? row
          : Material(
              type: MaterialType.transparency,
              child: InkWell(borderRadius: BorderRadius.circular(AuraRadius.md), onTap: onTap, child: row),
            ),
    );
    if (reason != null) body = Tooltip(message: reason, child: body);

    return Padding(padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs), child: body);
  }
}
