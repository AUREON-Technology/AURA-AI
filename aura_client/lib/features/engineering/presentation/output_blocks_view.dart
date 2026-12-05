// What a run or a joined session produced: commands with their output, test summaries, diffs.
// Status is said in words as well as by colour.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_terminal_view.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class OutputBlocksView extends StatelessWidget {
  const OutputBlocksView({super.key, required this.blocks});

  final List<OutputBlock> blocks;

  @override
  Widget build(BuildContext context) => Column(
        key: const Key('output-blocks'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final block in blocks) ...[
            switch (block) {
              CommandBlock() => _CommandBlockView(block),
              TestBlock() => _TestBlockView(block),
              DiffBlock() => _DiffBlockView(block),
            },
            const SizedBox(height: AuraSpacing.sm),
          ],
        ],
      );
}

String _exit(BuildContext context, int? code) => code == null
    ? ''
    : code == 0
        ? context.l10n.engineerBlockPassed
        : context.l10n.engineerBlockExitCode(code);

class _CommandBlockView extends StatelessWidget {
  const _CommandBlockView(this.block);

  final CommandBlock block;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final ok = block.exitCode == null || block.exitCode == 0;
    final body = [block.stdout, block.stderr].where((t) => t.trim().isNotEmpty).join('\n');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(children: [
          Icon(ok ? Icons.check_circle_outline : Icons.error_outline, size: 16, color: ok ? palette.success : palette.danger),
          const SizedBox(width: AuraSpacing.xs),
          Expanded(child: Text(block.command, style: AuraTypography.code(palette, fontSize: 12), overflow: TextOverflow.ellipsis)),
          Text(_exit(context, block.exitCode), key: const Key('block-exit'), style: TextStyle(color: ok ? palette.success : palette.danger)),
        ]),
        if (body.isNotEmpty) SandboxTerminalView(body: body),
        if (block.truncated)
          Text(context.l10n.engineerBlockCut, key: const Key('block-cut'), style: TextStyle(fontSize: 12, color: palette.warning)),
      ],
    );
  }
}

class _TestBlockView extends StatelessWidget {
  const _TestBlockView(this.block);

  final TestBlock block;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final failed = (block.failed ?? 0) > 0 || (block.exitCode ?? 0) != 0;
    return AuraCard(
      child: Row(children: [
        Icon(failed ? Icons.error_outline : Icons.check_circle_outline, color: failed ? palette.danger : palette.success),
        const SizedBox(width: AuraSpacing.sm),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(failed ? context.l10n.engineerBlockTestsFailed : context.l10n.engineerBlockTestsPassed,
                key: const Key('block-test-status'), style: const TextStyle(fontWeight: FontWeight.w600)),
            if (block.summary.isNotEmpty) Text(block.summary, key: const Key('block-test-summary')),
          ]),
        ),
      ]),
    );
  }
}

class _DiffBlockView extends StatelessWidget {
  const _DiffBlockView(this.block);

  final DiffBlock block;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final counts = block.added == null
        ? ''
        : block.removed == null
            ? context.l10n.engineerChangeCountsUnknown(block.added!)
            : context.l10n.engineerChangeCounts(block.added!, block.removed!);
    final heading = '${block.path}  $counts'.trimRight();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(heading, style: AuraTypography.code(palette, fontSize: 12)),
        if (block.diff.trim().isNotEmpty) SandboxDiffView(diffText: block.diff),
      ],
    );
  }
}
