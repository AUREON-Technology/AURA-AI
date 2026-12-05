/// Test & Debug: drives the existing DAP debug session and lists breakpoints.
///
/// The "test" half (discovery, run, results) is not built; the panel says so instead of showing a
/// control that does nothing.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/debug/debug_notifier.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';

class TestDebugPanel extends ConsumerWidget {
  const TestDebugPanel({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final debug = ref.watch(debugNotifierProvider);
    final notifier = ref.read(debugNotifierProvider.notifier);
    final root = ref.watch(workspaceNotifierProvider).activeWorkspace?.rootPath;
    final activePath = ref.watch(editorNotifierProvider).activeTab?.path;
    final canStart = !debug.isActive && root != null && activePath != null;
    final paused = debug.status == DebugStatus.paused;
    final lines = <(String, int)>[
      for (final e in debug.breakpoints.entries)
        for (final line in (e.value.toList()..sort())) (e.key, line),
    ];
    Widget action(IconData icon, String tip, VoidCallback? onTap) =>
        IconButton(tooltip: tip, icon: Icon(icon, size: 18), onPressed: onTap);
    return Container(
      color: palette.surface,
      child: ListView(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, AuraSpacing.xs),
            child: Text(l10n.ideTestDebugTitle.toUpperCase(),
                style: TextStyle(color: palette.textSecondary, fontSize: 11, fontWeight: FontWeight.w600)),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
            child: Text(l10n.ideTestDebugStatus(debug.status.name),
                style: TextStyle(color: palette.textPrimary, fontSize: 12)),
          ),
          Padding(
            padding: const EdgeInsets.all(AuraSpacing.md),
            child: FilledButton.icon(
              icon: const Icon(Icons.play_arrow, size: 16),
              label: Text(l10n.ideTestDebugRunFile),
              onPressed: canStart ? () => notifier.start(rootPath: root, scriptPath: activePath) : null,
            ),
          ),
          if (root != null && activePath == null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
              child: Text(l10n.ideTestDebugNoFile, style: TextStyle(color: palette.textDisabled, fontSize: 12)),
            ),
          Row(children: [
            const SizedBox(width: AuraSpacing.sm),
            action(Icons.play_arrow, l10n.ideTestDebugContinue, paused ? notifier.continue_ : null),
            action(Icons.redo, l10n.ideTestDebugStepOver, paused ? notifier.stepOver : null),
            action(Icons.subdirectory_arrow_right, l10n.ideTestDebugStepIn, paused ? notifier.stepIn : null),
            action(Icons.subdirectory_arrow_left, l10n.ideTestDebugStepOut, paused ? notifier.stepOut : null),
            action(Icons.stop, l10n.ideTestDebugStop, debug.isActive ? notifier.stop : null),
          ]),
          if (debug.error != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
              child: Text(debug.error!, style: TextStyle(color: palette.danger, fontSize: 12)),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(AuraSpacing.md, AuraSpacing.md, AuraSpacing.md, AuraSpacing.xs),
            child: Text(l10n.ideTestDebugBreakpoints.toUpperCase(),
                style: TextStyle(color: palette.textSecondary, fontSize: 11, fontWeight: FontWeight.w600)),
          ),
          if (lines.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
              child: Text(l10n.ideTestDebugNoBreakpoints, style: TextStyle(color: palette.textDisabled, fontSize: 12)),
            )
          else
            for (final (path, line) in lines)
              ListTile(
                dense: true,
                leading: Icon(Icons.circle, size: 10, color: palette.danger),
                title: Text('$path:$line', overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12)),
                trailing: IconButton(
                  tooltip: l10n.ideTestDebugRemoveBreakpoint,
                  icon: const Icon(Icons.close, size: 14),
                  onPressed: () => notifier.toggleBreakpoint(path, line),
                ),
              ),
          Padding(
            padding: const EdgeInsets.all(AuraSpacing.md),
            child: Text(l10n.ideTestDebugTestsNotBuilt, style: TextStyle(color: palette.textDisabled, fontSize: 12)),
          ),
        ],
      ),
    );
  }
}
