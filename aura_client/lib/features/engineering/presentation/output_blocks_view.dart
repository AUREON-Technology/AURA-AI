// What a run or a joined session produced: commands with their output, test summaries, diffs.
// Status is said in words as well as by colour.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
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
  Widget build(BuildContext context) => CommandOutputBlock(
        command: block.command,
        exitCode: block.exitCode,
        output: [block.stdout, block.stderr].where((t) => t.trim().isNotEmpty).join('\n'),
        truncated: block.truncated,
      );
}

/// One command and what it printed, as a single bordered box (the navy design's command block):
/// a header with `>_ command` and "Passed" or "Failed, exit code N" in the success or danger
/// colour, and the output below it in the code face. The word carries the result, never colour
/// alone; a command still running (no exit code) shows no result.
class CommandOutputBlock extends StatelessWidget {
  const CommandOutputBlock({
    super.key,
    required this.command,
    this.exitCode,
    this.output = '',
    this.truncated = false,
  });

  /// The terminal prompt mark before the command; not a word, so not translated.
  static const _prompt = '>_';

  final String command;
  final int? exitCode;
  final String output;
  final bool truncated;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final ok = exitCode == null || exitCode == 0;
    final resultColor = ok ? palette.success : palette.danger;
    return Container(
      key: const Key('command-block'),
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm + 2),
            child: Row(children: [
              // The prompt mark and the command read left to right whatever the app language.
              Expanded(
                child: LtrContent(
                  child: Row(children: [
                    ExcludeSemantics(
                      child: Text(_prompt, style: AuraTypography.code(palette, color: palette.textSecondary, fontSize: 13)),
                    ),
                    const SizedBox(width: AuraSpacing.sm),
                    Expanded(
                      child: Text(
                        command,
                        key: const Key('block-command'),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: AuraTypography.code(palette, fontSize: 13),
                      ),
                    ),
                  ]),
                ),
              ),
              if (exitCode != null) ...[
                const SizedBox(width: AuraSpacing.sm),
                Text(
                  _exit(context, exitCode),
                  key: const Key('block-exit'),
                  style: Theme.of(context).textTheme.labelLarge?.copyWith(color: resultColor),
                ),
              ],
            ]),
          ),
          if (output.isNotEmpty) ...[
            Divider(height: 1, thickness: 1, color: palette.border),
            SandboxTerminalView(body: output, bare: true),
          ],
          if (truncated)
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.xs, AuraSpacing.md, AuraSpacing.sm),
              child: Text(
                context.l10n.engineerBlockCut,
                key: const Key('block-cut'),
                style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.warning),
              ),
            ),
        ],
      ),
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
