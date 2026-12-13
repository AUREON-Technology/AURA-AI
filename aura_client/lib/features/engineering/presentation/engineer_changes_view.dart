// The "Changes" view of one recorded file change: its path, `+A −R` and a unified diff, with copy.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/side_by_side_diff_view.dart';
import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// `+9 −2`, or `+9` alone when the server could not tell how many lines went (unknown is not zero).
String changeCounts(BuildContext context, EngineerRun run) {
  final added = run.linesAdded;
  if (added == null) return '';
  final removed = run.linesRemoved;
  return removed == null
      ? context.l10n.engineerChangeCountsUnknown(added)
      : context.l10n.engineerChangeCounts(added, removed);
}

/// Whether the server refused to show this file because it holds secrets.
bool isSecretFileRefusal(Object error) =>
    error is AuraApiError && error.statusCode == 403 && error.details['reason'] == 'secret_file';

/// How a diff is laid out: the unified view, or old and new side by side (UX-12).
enum DiffLayout { unified, sideBySide }

/// The layout last chosen, for every diff opened after it in this run of the app. Side by side is
/// offered only where two columns of code fit ([kSideBySideMinWidth]).
final diffLayoutChoice = ValueNotifier<DiffLayout>(DiffLayout.unified);

/// The narrowest width side by side is offered at: below it each column is too narrow to read.
const double kSideBySideMinWidth = 720;

/// One recorded run's change: reads its diff from the run record.
class EngineerChangesView extends ConsumerWidget {
  const EngineerChangesView({super.key, required this.run});

  final EngineerRun run;

  @override
  Widget build(BuildContext context, WidgetRef ref) => EngineerChangesBody(
        counts: changeCounts(context, run),
        diff: ref.watch(engineerRunDiffProvider(run.id)),
        onRetry: () => ref.invalidate(engineerRunDiffProvider(run.id)),
      );
}

/// The "Changes" view of one file change, whatever it was read from: `+A −R`, copy, the diff with
/// its notes (cut short, built from what was asked for), and words for a secret file, no change and
/// a failed read. The file screen and a run's detail both show it.
class EngineerChangesBody extends StatelessWidget {
  const EngineerChangesBody({
    super.key,
    required this.counts,
    required this.diff,
    required this.onRetry,
    this.showBasis = true,
    this.fileView = false,
  });

  /// `+9 −2`, or empty when not known.
  final String counts;
  final AsyncValue<RunDiff> diff;
  final VoidCallback onRetry;

  /// Says the diff is built from what was asked for: true only of a recorded run. A cloud workspace
  /// or the IDE reads the file itself.
  final bool showBasis;

  /// The file view's look: no title row (the file view's app bar has the name, counts and Copy),
  /// the diff edge to edge with a line-number gutter and tinted rows, and the words around it inset.
  final bool fileView;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = diff;
    // In the file view the diff runs edge to edge; everything around it keeps the page's margin.
    Widget inset(Widget child) =>
        fileView ? Padding(padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg), child: child) : child;
    return Column(
      key: const Key('engineer-changes'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (!fileView) Row(
          children: [
            Expanded(
              child: Text(l10n.engineerChangesTitle, style: Theme.of(context).textTheme.bodySmall?.copyWith(fontWeight: FontWeight.w600)),
            ),
            Text(counts, key: const Key('change-counts'), style: AuraTypography.code(palette, color: palette.textSecondary)),
            if (async.hasValue)
              IconButton(
                key: const Key('copy-diff'),
                tooltip: l10n.engineerChangesCopy,
                icon: Icon(Icons.copy, size: 18, color: palette.textSecondary),
                onPressed: () => Clipboard.setData(ClipboardData(text: async.requireValue.diff)),
              ),
          ],
        ),
        async.when(
          loading: () => fileView
              ? const _DiffSkeleton()
              : const Padding(padding: EdgeInsets.all(AuraSpacing.md), child: LinearProgressIndicator()),
          error: (e, _) => inset(isSecretFileRefusal(e)
              ? Text(l10n.engineerChangesSecret, key: const Key('changes-secret'), style: TextStyle(color: palette.textSecondary))
              : AuraFailureView(failure: AuraFailure.from(e), compact: true, onRetry: onRetry)),
          data: (diff) => diff.diff.trim().isEmpty
              ? inset(Text(l10n.engineerChangesNone, key: const Key('changes-none')))
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    LayoutBuilder(
                      builder: (context, constraints) => ValueListenableBuilder<DiffLayout>(
                        valueListenable: diffLayoutChoice,
                        builder: (context, layout, _) {
                          final roomy = constraints.maxWidth >= kSideBySideMinWidth;
                          final sideBySide = roomy && layout == DiffLayout.sideBySide;
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              if (roomy)
                                inset(SegmentedButton<DiffLayout>(
                                  key: const Key('diff-layout'),
                                  showSelectedIcon: false,
                                  segments: [
                                    ButtonSegment(
                                      value: DiffLayout.unified,
                                      icon: const Icon(Icons.view_agenda_outlined, size: 16),
                                      label: Text(l10n.diffLayoutUnified),
                                    ),
                                    ButtonSegment(
                                      value: DiffLayout.sideBySide,
                                      icon: const Icon(Icons.vertical_split_outlined, size: 16),
                                      label: Text(l10n.diffLayoutSideBySide),
                                    ),
                                  ],
                                  selected: {layout},
                                  onSelectionChanged: (s) => diffLayoutChoice.value = s.first,
                                )),
                              sideBySide
                                  ? inset(SideBySideDiffView(diffText: diff.diff))
                                  : SandboxDiffView(diffText: diff.diff, lineNumbers: fileView),
                            ],
                          );
                        },
                      ),
                    ),
                    const SizedBox(height: AuraSpacing.xs),
                    if (diff.truncated)
                      inset(Text(l10n.engineerChangesCut, key: const Key('changes-cut'), style: TextStyle(fontSize: 12, color: palette.warning))),
                    if (showBasis)
                      inset(Text(l10n.engineerChangesBasis, style: TextStyle(fontSize: 12, color: palette.textSecondary))),
                  ],
                ),
        ),
      ],
    );
  }
}

/// Rows shaped like a diff while it loads: a short gutter and lines of varied length.
class _DiffSkeleton extends StatelessWidget {
  const _DiffSkeleton();

  @override
  Widget build(BuildContext context) => Padding(
        key: const Key('changes-loading'),
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.sm),
        child: Column(
          children: [
            for (final f in const [0.6, 0.8, 0.45, 0.7, 0.55, 0.75])
              Padding(
                padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                child: Row(
                  children: [
                    const AuraSkeleton(height: 12, width: 24),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: FractionallySizedBox(
                        alignment: AlignmentDirectional.centerStart,
                        widthFactor: f,
                        child: const AuraSkeleton(height: 12),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ),
      );
}
